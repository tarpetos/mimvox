use std::path::Path;

use anyhow::{Context, anyhow};
use deep_filter_rt::tract::{DfParams, DfTract, RuntimeParams};
use ndarray::{Array2, ArrayView1};
use rubato::audioadapter_buffers::direct::InterleavedSlice;
use rubato::{Fft, FixedSync, Resampler};

const RATE: u32 = 48_000;

/// Writes `input` with its background noise removed to `output`, at the input's sample rate. `input` is not changed.
pub fn clean_file(input: &Path, output: &Path) -> anyhow::Result<()> {
    let (mono, rate) = super::read_wav_mono(input)?;
    let cleaned = resample(&clean(&resample(&mono, rate, RATE)?)?, RATE, rate)?;
    let part = output.with_extension("part");
    super::write_wav(&part, &cleaned[..mono.len().min(cleaned.len())], rate)?;
    std::fs::rename(&part, output).with_context(|| format!("cannot write {}", output.display()))
}

/// Removes background noise from mono 48 kHz audio; the result is as long as the input.
pub fn clean(x: &[f32]) -> anyhow::Result<Vec<f32>> {
    // The default thresholds skip the model on some frames: speech over talking scored PESQ 1.69 with them and 2.51
    // without, as the original DeepFilterNet3 does.
    let params = RuntimeParams::default().with_thresholds(-100.0, 100.0, 100.0);
    let mut df = DfTract::new(DfParams::default(), &params).map_err(|e| anyhow!("{e}"))?;
    let (hop, delay) = (df.hop_size, df.delay());
    let mut padded = x.to_vec();
    padded.resize((x.len() + delay).div_ceil(hop) * hop, 0.0);
    let mut noisy = Array2::<f32>::zeros((1, hop));
    let mut enhanced = Array2::<f32>::zeros((1, hop));
    let mut out = Vec::with_capacity(padded.len());
    for frame in padded.chunks_exact(hop) {
        noisy.row_mut(0).assign(&ArrayView1::from(frame));
        df.process(noisy.view(), enhanced.view_mut()).map_err(|e| anyhow!("{e}"))?;
        out.extend(enhanced.iter());
    }
    Ok(out[delay..delay + x.len()].to_vec())
}

fn resample(x: &[f32], from: u32, to: u32) -> anyhow::Result<Vec<f32>> {
    if from == to || x.is_empty() {
        return Ok(x.to_vec());
    }
    let mut resampler = Fft::<f32>::new(from as usize, to as usize, 1024, 1, FixedSync::Input)?;
    let input = InterleavedSlice::new(x, 1, x.len())?;
    let mut out = resampler.process_all(&input, x.len(), None)?.take_data();
    out.truncate(((x.len() as u64 * u64::from(to) + u64::from(from) / 2) / u64::from(from)) as usize);
    Ok(out)
}

#[cfg(test)]
pub(crate) mod tests {
    use std::f32::consts::{PI, TAU};
    use std::sync::Mutex;

    use super::*;

    /// Held by these tests and by timing tests: on a Windows runner the seek strip drew 0-7 frames in half a second
    /// while these ran beside it.
    pub(crate) static CPU: Mutex<()> = Mutex::new(());

    fn noise(len: usize) -> Vec<f32> {
        let mut seed = 1u32;
        (0..len)
            .map(|_| {
                seed = seed.wrapping_mul(1_664_525).wrapping_add(1_013_904_223);
                ((seed >> 8) as f32 / (1u32 << 24) as f32 - 0.5) * 0.05
            })
            .collect()
    }

    /// A pulse train at 120 Hz through three formant resonators, in syllables of 250 ms.
    fn vowel(len: usize) -> Vec<f32> {
        let mut states = [[0f32; 2]; 3];
        (0..len)
            .map(|i| {
                let pulse = if i % 400 == 0 { 1.0 } else { 0.0 };
                let mut y = 0.0;
                for (&(freq, width), s) in [(700.0, 80.0), (1220.0, 90.0), (2600.0, 120.0)].iter().zip(&mut states) {
                    let r = (-PI * width / RATE as f32).exp();
                    let out = pulse + 2.0 * r * (TAU * freq / RATE as f32).cos() * s[0] - r * r * s[1];
                    s[1] = s[0];
                    s[0] = out;
                    y += out;
                }
                0.02 * y * (0.5 - 0.5 * (TAU * 4.0 * i as f32 / RATE as f32).cos()).powi(2)
            })
            .collect()
    }

    fn rms(x: &[f32]) -> f32 {
        (x.iter().map(|s| s * s).sum::<f32>() / x.len() as f32).sqrt()
    }

    #[test]
    fn noise_goes_and_speech_stays() {
        let _cpu = CPU.lock();
        let len = RATE as usize * 2;
        let settled = RATE as usize / 2..len;
        let hiss = noise(len);
        assert!(rms(&clean(&hiss).unwrap()[settled.clone()]) < rms(&hiss[settled.clone()]) * 0.1);
        let speech = vowel(len);
        let out = clean(&speech).unwrap();
        assert_eq!(out.len(), len);
        assert!(rms(&out[settled.clone()]) > rms(&speech[settled]) * 0.5);
    }

    #[test]
    fn a_file_keeps_its_rate_and_length_and_the_original_stays() {
        let _cpu = CPU.lock();
        let dir = std::env::temp_dir().join(format!("mimvox-denoise-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let (input, output) = (dir.join("take.wav"), dir.join("take.clean.wav"));
        super::super::write_wav(&input, &noise(44_100), 44_100).unwrap();
        let before = std::fs::read(&input).unwrap();
        clean_file(&input, &output).unwrap();
        let (out, rate) = super::super::read_wav_mono(&output).unwrap();
        assert_eq!((out.len(), rate), (44_100, 44_100));
        assert_eq!(std::fs::read(&input).unwrap(), before);
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
