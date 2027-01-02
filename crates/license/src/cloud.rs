use serde::{Deserialize, Serialize};
use std::cmp::Reverse;
use std::collections::BTreeMap;

pub const V: u8 = 1;
/// Seconds a `wait` request is held open at most.
pub const WAIT_S: u64 = 50;
/// The app has names for so many speeds: of a longer price list it offers the first ones.
pub const TIERS: usize = 3;
pub const MAX_TIERS: usize = 8;
/// Bytes of the largest file the server links. A part that makes a larger one ends as failed with `too_large`: made
/// again it would be as large.
pub const MAX_FILE: u64 = 2 << 30;

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Proof {
    pub v: u8,
    #[serde(rename = "licence")]
    pub license: String,
    pub device: String,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Kind {
    Speak,
    Book,
    Dub,
    Train,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Unit {
    Chars,
    MediaSeconds,
    TrainSteps,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Prices {
    pub rev: u32,
    /// Workers per tier, slowest first.
    pub workers: Vec<u8>,
    pub starter: u32,
    pub keep_days: u8,
    pub consent: u32,
    pub rows: Vec<Price>,
    pub packs: Vec<Pack>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Price {
    pub kind: Kind,
    /// A speech model's id; empty for a row that holds for every model.
    pub model: String,
    pub unit: Unit,
    /// Credits for 1,000,000 units, per tier.
    pub per_million: Vec<u32>,
    /// Credits added once to every job, per tier: the start of its workers. Empty for none.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    base: Vec<u32>,
    pub min_units: u64,
    pub max_units: u64,
    /// One worker's seconds for one unit.
    pub secs_per_unit: f32,
    pub start_s: f32,
    /// Graphics cards in each worker, per tier; empty for one each. Only training uses more than one.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    cards: Vec<u8>,
    /// How many times faster the work itself measured at each tier's cards than with one; empty for no difference.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    speed: Vec<f32>,
}

impl Price {
    pub fn base(&self, tier: usize) -> u32 {
        self.base.get(tier).copied().unwrap_or(0)
    }

    pub fn cards(&self, tier: usize) -> u8 {
        self.cards.get(tier).copied().unwrap_or(1)
    }

    pub fn speed(&self, tier: usize) -> f32 {
        self.speed.get(tier).copied().unwrap_or(1.0)
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Pack {
    pub id: String,
    pub credits: u32,
    pub usd_cents: u32,
    pub czk_halere: u32,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Offer {
    pub tier: u8,
    pub workers: u8,
    pub cards: u8,
    pub credits: u32,
    pub about_s: f32,
}

impl Prices {
    /// The row of this kind for this model, else the row of this kind with an empty model.
    pub fn row(&self, kind: Kind, model: &str) -> Option<&Price> {
        let of = |model: &str| self.rows.iter().find(|r| r.kind == kind && r.model == model);
        of(model).or_else(|| of(""))
    }

    /// The row has a price for each tier of the list. The client leaves out a row that has not; a server checks its own.
    pub fn is_whole(&self, row: &Price) -> bool {
        let tiers = self.workers.len();
        let fits = |len: usize| len == 0 || len == tiers;
        (1..=MAX_TIERS).contains(&tiers)
            && row.per_million.len() == tiers
            && fits(row.base.len())
            && fits(row.cards.len())
            && fits(row.speed.len())
    }

    /// One offer per tier that uses a different number of workers or cards, slowest first; empty when the job is too
    /// small, too large or has no row.
    pub fn offers(&self, kind: Kind, model: &str, parts: &[u64]) -> Vec<Offer> {
        let Some(row) = self.row(kind, model).filter(|row| self.is_whole(row)) else { return Vec::new() };
        let units = parts.iter().fold(0, |sum: u64, part| sum.saturating_add(*part));
        if units < row.min_units || units > row.max_units {
            return Vec::new();
        }
        let mut offers: Vec<Offer> = Vec::new();
        for (tier, (&most, &per_million)) in self.workers.iter().zip(&row.per_million).take(TIERS).enumerate() {
            let workers = usize::from(most).min(parts.len()) as u8;
            let cards = row.cards(tier);
            if offers.last().is_some_and(|o| (o.workers, o.cards) == (workers, cards)) {
                continue;
            }
            let groups = split(parts, workers.into());
            let heaviest: u64 = groups.iter().map(|g| g.iter().map(|&i| parts[i]).sum()).max().unwrap_or(0);
            offers.push(Offer {
                tier: tier as u8,
                workers,
                cards,
                credits: credits(row.base(tier), per_million, units),
                about_s: row.start_s + heaviest as f32 * row.secs_per_unit / row.speed(tier),
            });
        }
        offers
    }
}

/// `base` and the price of the units, rounded up to a whole credit. At least 1 unless `per_million` is 0.
pub fn credits(base: u32, per_million: u32, units: u64) -> u32 {
    let credits = units.saturating_mul(per_million.into()).div_ceil(1_000_000).saturating_add(base.into());
    u32::try_from(credits).unwrap_or(u32::MAX).max(per_million.min(1))
}

/// Indexes of `parts` in at most `workers` groups of nearly equal sums: longest part first, each into the
/// lightest group. No empty group; indexes ascend inside a group; groups are ordered by their first index.
pub fn split(parts: &[u64], workers: usize) -> Vec<Vec<usize>> {
    let mut longest_first: Vec<usize> = (0..parts.len()).collect();
    longest_first.sort_by_key(|&i| Reverse(parts[i]));
    let mut groups = vec![(0_u64, Vec::new()); workers.min(parts.len())];
    for i in longest_first {
        if let Some((sum, group)) = groups.iter_mut().min_by_key(|(sum, _)| *sum) {
            *sum = sum.saturating_add(parts[i]);
            group.push(i);
        }
    }
    let mut groups: Vec<Vec<usize>> = groups.into_iter().map(|(_, group)| group).filter(|g| !g.is_empty()).collect();
    for group in &mut groups {
        group.sort_unstable();
    }
    groups.sort_unstable();
    groups
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Balance {
    pub credits: i64,
    /// Seconds until a job of each tier would get its workers; empty when the server does not say.
    #[serde(default)]
    pub wait_s: Vec<u32>,
    /// The same for each model whose jobs wait for workers of their own, not for those of `wait_s`.
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub wait_of: BTreeMap<String, Vec<u32>>,
    /// Of the endpoint of `wait_s`; absent when that is not known.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub supply: Option<Supply>,
    /// Of each endpoint of `wait_of`; one without an entry is not known.
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub supply_of: BTreeMap<String, Supply>,
}

/// What the provider can give an endpoint's jobs now.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Supply {
    /// Workers that can start now or are at work for us, at most.
    pub workers: u16,
    /// Seconds that jobs sent while there were none usually waited; absent when that is not known.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub usual_s: Option<u32>,
}

impl Balance {
    /// The waits of a job with this model; empty when the server does not say.
    pub fn waits(&self, model: &str) -> &[u32] {
        self.wait_of.get(model).unwrap_or(&self.wait_s)
    }

    /// What a job with this model can get; `None` when that is not known.
    pub fn supply(&self, model: &str) -> Option<Supply> {
        if self.wait_of.contains_key(model) { self.supply_of.get(model).copied() } else { self.supply }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct NewJob {
    #[serde(flatten)]
    pub proof: Proof,
    pub r#ref: String,
    pub kind: Kind,
    pub model: String,
    pub tier: u8,
    pub parts: Vec<u64>,
    pub credits: u32,
    pub rev: u32,
    pub language: String,
    pub files: Vec<FileIn>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct FileIn {
    pub name: String,
    pub bytes: u64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Created {
    pub job: String,
    pub balance: i64,
    pub uploads: Vec<Link>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Link {
    pub name: String,
    pub url: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct JobRef {
    #[serde(flatten)]
    pub proof: Proof,
    pub job: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Wait {
    #[serde(flatten)]
    pub proof: Proof,
    /// Results are linked in this order: a job whose results cannot be stored now goes last.
    pub seen: Vec<Seen>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Seen {
    pub job: String,
    /// The `seq` of the job's last view, also when it is lower than one before: until the app sends that, every answer
    /// starts from the first result.
    pub seq: u64,
    /// The `next` of the job's last view; 0 asks from the start. An earlier `next` gives new links: after a restart, or
    /// when a link ran out before its file was fetched.
    #[serde(default)]
    pub after: u64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum State {
    Uploading,
    Starting,
    Making,
    Done,
    Failed,
    #[serde(rename = "cancelled")]
    Canceled,
    /// A state of a newer server: the app treats the job as not ended and keeps following it.
    #[serde(other, skip_serializing)]
    Unknown,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct View {
    pub job: String,
    pub seq: u64,
    pub state: State,
    /// 0 to 1, by delivered and reported units.
    pub pct: f32,
    pub about_s: Option<f32>,
    /// Seconds until the job gets its first worker, while it has none.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub wait_s: Option<u32>,
    /// Only while the job is starting: the workers there were at the send, and the usual wait as it is now.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub supply: Option<Supply>,
    pub results: Vec<Made>,
    /// 0 until a worker has begun the job.
    pub charged: u32,
    pub returned: u32,
    pub balance: i64,
    pub error: Option<Fault>,
    /// RFC 3339; set once the job has ended.
    pub keep_until: Option<String>,
    /// The place of the last of `results`, or the `after` that was asked with when there are none. It can be lower than
    /// that `after` when the server was restored: keep what is stored and take the rest by name.
    #[serde(default)]
    pub next: u64,
    /// The job has results after `next` already.
    #[serde(default)]
    pub more: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Made {
    pub name: String,
    pub url: String,
    pub bytes: u64,
    pub sha256: String,
    pub index: Option<u32>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Fault {
    pub code: String,
    pub message: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Work {
    pub job: String,
    pub part: u32,
    pub kind: Kind,
    /// The model that was paid for. The worker refuses (`mismatch`) a recipe of another kind, or whose params make the
    /// engine use another model.
    #[serde(default)]
    pub model: String,
    /// The buyer's license number, for the mark.
    pub number: u32,
    pub language: String,
    /// Positions in the job's parts that this worker makes.
    pub indexes: Vec<u32>,
    pub units: Vec<u64>,
    pub inputs: Vec<Link>,
    /// Seconds left for this part, counted from this answer.
    pub deadline_s: u32,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Report {
    pub pct: f32,
    pub delivered: Vec<Delivered>,
    pub end: Option<End>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Delivered {
    pub name: String,
    pub bytes: u64,
    pub sha256: String,
    pub index: Option<u32>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "end", rename_all = "snake_case")]
pub enum End {
    Done { work_s: f32, audio_s: f32 },
    Failed { code: String, message: String },
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Recipe {
    pub kind: Kind,
    /// The engine request's params, as the app would send them to its own engine.
    pub params: serde_json::Value,
    pub voices: Vec<VoiceIn>,
    /// Speak: the text's parts in order; a worker makes one WAV for each of its parts.
    #[serde(default)]
    pub texts: Vec<String>,
    /// Book: for each part, the positions in `params.chapters` it reads.
    #[serde(default)]
    pub chapters: Vec<Vec<u32>>,
    /// The media file's name among the inputs (Redub).
    #[serde(default)]
    pub media: Option<String>,
    /// Dataset parts among the inputs, in order (training).
    #[serde(default)]
    pub dataset: Vec<String>,
}

/// Whole seconds of a media file, rounded up; at least 1.
pub fn media_units(seconds: f64) -> u64 {
    (seconds.ceil() as u64).max(1)
}

/// Minutes of a dataset times the epochs of its training, rounded up; at least 1.
pub fn train_units(ms: u64, epochs: u32) -> u64 {
    ms.saturating_mul(epochs.into()).div_ceil(60_000).max(1)
}

/// A WAV file's length from its header, rounded down; no more than the file holds.
pub fn wav_ms(path: &std::path::Path) -> std::io::Result<u64> {
    use std::io::{Error, ErrorKind, Read, Seek, SeekFrom};

    let not_wav = || Error::new(ErrorKind::InvalidData, "not a WAV file");
    let mut file = std::fs::File::open(path)?;
    let size = file.metadata()?.len();
    let mut riff = [0; 12];
    file.read_exact(&mut riff)?;
    if &riff[..4] != b"RIFF" || &riff[8..] != b"WAVE" {
        return Err(not_wav());
    }
    let mut rate = 0;
    loop {
        let mut head = [0; 8];
        file.read_exact(&mut head)?;
        let [.., a, b, c, d] = head;
        let (start, bytes) = (file.stream_position()?, u64::from(u32::from_le_bytes([a, b, c, d])));
        match &head[..4] {
            b"fmt " => {
                let mut fmt = [0; 12];
                file.read_exact(&mut fmt)?;
                let [.., a, b, c, d] = fmt;
                rate = u64::from(u32::from_le_bytes([a, b, c, d]));
            }
            b"data" => {
                let held = bytes.min(size.saturating_sub(start));
                return (held * 1000).checked_div(rate).filter(|_| held > 0).ok_or_else(not_wav);
            }
            _ => {}
        }
        file.seek(SeekFrom::Start(start + bytes + bytes % 2))?;
    }
}

/// Characters in each part of a Speak or Book recipe; none when a part has no size or the kind is not text.
pub fn text_units(recipe: &Recipe) -> Option<Vec<u64>> {
    let sizes: Option<Vec<u64>> = match recipe.kind {
        Kind::Speak => Some(recipe.texts.iter().map(|text| chars(text)).collect()),
        Kind::Book => {
            let titles = recipe.params["read_titles"] != false;
            let chapter = |&at: &u32| {
                let chapter = recipe.params["chapters"].get(at as usize)?;
                let title = if titles { chars(chapter["title"].as_str()?) } else { 0 };
                Some(chars(chapter["text"].as_str()?) + title)
            };
            recipe.chapters.iter().map(|part| part.iter().map(chapter).sum()).collect()
        }
        Kind::Dub | Kind::Train => None,
    };
    sizes.filter(|sizes| !sizes.contains(&0))
}

fn chars(text: &str) -> u64 {
    text.chars().count() as u64
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct VoiceIn {
    pub id: String,
    pub file: String,
}

#[cfg(feature = "client")]
pub mod client {
    use super::{Price, Prices, Proof, V};
    pub use crate::client::NOT_CONNECTED;
    use crate::client::{TIMEOUT, error_code, exchange, fetch, is_offline, post, within};
    use crate::{Store, keys};
    use ed25519_dalek::VerifyingKey;
    use serde::de::DeserializeOwned;
    use serde::{Deserialize, Serialize};
    use std::time::Duration;

    const MAX_REPLY: u64 = 1024 * 1024;

    #[derive(Clone, Debug, PartialEq, Eq)]
    pub enum Refused {
        NotActive,
        Revoked,
        NotALicense,
        NoCredits {
            balance: i64,
        },
        PriceChanged,
        TooMany,
        /// Ask again later: the request changed nothing on the server.
        Busy,
        /// No graphics card is free for a new job.
        NoMachine,
        Closed,
        NotFound,
        /// An English technical reason for the log, never a license, a name or a device id.
        Unreachable(String),
    }

    impl Refused {
        /// The connection failed, not the server or this computer.
        pub fn offline(&self) -> bool {
            matches!(self, Refused::Unreachable(why) if is_offline(why))
        }
    }

    /// The license's id and the proof of it; `None` without a license file on this computer.
    pub fn proof(store: &Store) -> Option<(String, Proof)> {
        proof_with(store, &keys())
    }

    fn proof_with(store: &Store, keys: &[VerifyingKey]) -> Option<(String, Proof)> {
        let (opened, license) = store.license_text(keys)?;
        Some((opened.id, Proof { v: V, license, device: store.device().ok()? }))
    }

    /// Blocking. Leaves out the rows this version cannot read: a newer server may sell a kind of job it does not know.
    pub fn prices(server: &str) -> Result<Prices, Refused> {
        let get = |url| fetch(url, None, TIMEOUT, MAX_REPLY);
        let mut prices: serde_json::Value = read(within(server, "/v1/cloud/prices", TIMEOUT, get))?;
        if let Some(rows) = prices.get_mut("rows").and_then(|rows| rows.as_array_mut()) {
            rows.retain(|row| Price::deserialize(row).is_ok());
        }
        let mut prices: Prices = serde_json::from_value(prices).map_err(|_| unexpected())?;
        let rows = std::mem::take(&mut prices.rows);
        prices.rows = rows.into_iter().filter(|row| prices.is_whole(row)).collect();
        Ok(prices)
    }

    /// Blocking. POSTs `body` to `/v1/cloud/<path>` and reads `T` or the refusal.
    pub fn ask<T: DeserializeOwned>(
        server: &str,
        path: &str,
        body: &impl Serialize,
        timeout: Duration,
    ) -> Result<T, Refused> {
        let body = serde_json::to_value(body)
            .map_err(|_| Refused::Unreachable("the request could not be written".to_owned()))?;
        let send = move |url, body| exchange(url, body, timeout, MAX_REPLY);
        read(post(server, &format!("/v1/cloud/{path}"), &body, timeout, send))
    }

    fn read<T: DeserializeOwned>(answer: Result<(u16, String), String>) -> Result<T, Refused> {
        let (status, body) = answer.map_err(Refused::Unreachable)?;
        if status == 200 {
            return serde_json::from_str(&body).map_err(|_| unexpected());
        }
        Err(refusal(status, &body).unwrap_or_else(|| Refused::Unreachable(format!("the server answered {status}"))))
    }

    fn unexpected() -> Refused {
        Refused::Unreachable("the reply is not what was asked for".to_owned())
    }

    fn refusal(status: u16, body: &str) -> Option<Refused> {
        let code = error_code(body);
        // The proxy before the server answers 429 with a page of its own.
        if status == 429 && code.as_deref() != Some("too_many") {
            return Some(Refused::Busy);
        }
        Some(match (status, code?.as_str()) {
            (400, "not_a_licence") => Refused::NotALicense,
            (402, "no_credits") => {
                let body: serde_json::Value = serde_json::from_str(body).ok()?;
                Refused::NoCredits { balance: body.get("balance")?.as_i64()? }
            }
            (403, "not_active") => Refused::NotActive,
            (403, "revoked") => Refused::Revoked,
            (404, "not_found") => Refused::NotFound,
            (409, "price_changed") => Refused::PriceChanged,
            (429, "too_many") => Refused::TooMany,
            (503, "closed") => Refused::Closed,
            (503, "no_machine") => Refused::NoMachine,
            _ => return None,
        })
    }

    #[cfg(test)]
    mod tests {
        use super::*;
        use crate::cloud::{Balance, Kind};
        use crate::{License, seal};
        use std::io::{Read, Write};
        use std::net::TcpListener;
        use std::sync::mpsc::{Receiver, channel};

        fn proof() -> Proof {
            Proof { v: 1, license: "L".into(), device: "d".into() }
        }

        fn balance(server: &str, proof: &Proof) -> Result<i64, Refused> {
            ask::<Balance>(server, "balance", proof, TIMEOUT).map(|balance| balance.credits)
        }

        /// Answers one request and gives the request's text.
        fn once(status: u16, body: &str) -> (String, Receiver<String>) {
            in_turn(&[(status, body)])
        }

        /// Answers one request after another and gives each request's text.
        fn in_turn(answers: &[(u16, &str)]) -> (String, Receiver<String>) {
            let listener = TcpListener::bind("127.0.0.1:0").unwrap();
            let server = format!("http://{}", listener.local_addr().unwrap());
            let (sender, asked) = channel();
            let answers: Vec<String> = answers
                .iter()
                .map(|(status, body)| format!("HTTP/1.1 {status} X\r\nContent-Length: {}\r\n\r\n{body}", body.len()))
                .collect();
            std::thread::spawn(move || {
                for answer in answers {
                    let (mut conn, _) = listener.accept().unwrap();
                    let mut request = String::new();
                    let mut chunk = [0u8; 8192];
                    while !request
                        .split_once("\r\n\r\n")
                        .is_some_and(|(head, body)| head.starts_with("GET") || body.ends_with('}'))
                    {
                        let n = conn.read(&mut chunk).unwrap();
                        assert!(n > 0, "the request was cut");
                        request.push_str(std::str::from_utf8(&chunk[..n]).unwrap());
                    }
                    let _ = sender.send(request);
                    conn.write_all(answer.as_bytes()).unwrap();
                }
            });
            (server, asked)
        }

        #[test]
        fn a_request_carries_the_proof_as_the_server_reads_it() {
            let (server, asked) = once(200, r#"{"credits":-400}"#);
            assert_eq!(balance(&server, &proof()), Ok(-400));
            let request = asked.recv().unwrap();
            assert!(request.starts_with("POST /v1/cloud/balance "), "{request}");
            assert!(request.ends_with(r#"{"device":"d","licence":"L","v":1}"#), "{request}");
        }

        #[test]
        fn the_prices_are_read_without_a_proof() {
            let text = r#"{"rev":3,"workers":[1,3,8],"starter":300,"keep_days":7,"consent":1,"rows":[],"packs":[]}"#;
            let (server, asked) = once(200, text);
            assert_eq!(prices(&server).unwrap().rev, 3);
            let request = asked.recv().unwrap();
            assert!(request.starts_with("GET /v1/cloud/prices "), "{request}");
            assert!(request.ends_with("\r\n\r\n"), "{request}");
        }

        const NEWER: &str = r#"{"rev":3,"workers":[1,3,8],"starter":300,"keep_days":7,"consent":1,"packs":[],"rows":[
            {"kind":"sing","model":"","unit":"chars","per_million":[1000,1000,1000],"min_units":1,"max_units":9,"secs_per_unit":1.0,"start_s":1.0},
            {"kind":"dub","model":"","unit":"media_seconds","per_million":[170000,170000,170000],"min_units":60,"max_units":14400,"secs_per_unit":1.0,"start_s":90.0},
            {"kind":"speak","model":"","unit":"pages","per_million":[1000,1000,1000],"min_units":1,"max_units":9,"secs_per_unit":1.0,"start_s":1.0},
            {"kind":"book","model":"zonos","unit":"chars","per_million":[2000,4000,8000],"min_units":1,"max_units":9,"secs_per_unit":0.0032,"start_s":1.0}]}"#;

        #[test]
        fn a_row_of_a_newer_kind_or_unit_is_skipped_and_the_others_are_kept() {
            let (server, _asked) = once(200, NEWER);
            let kinds: Vec<_> = prices(&server).unwrap().rows.iter().map(|row| row.kind).collect();
            assert_eq!(kinds, [Kind::Dub, Kind::Book]);
            assert!(serde_json::from_str::<Prices>(NEWER).is_err(), "the server refuses its own file with such a row");
        }

        /// A list with these tiers, a book row, and a redub row with these prices and `more` fields.
        fn tiers(workers: &str, book: &str, dub: &str, more: &str) -> Prices {
            let row = |kind: &str, per_million: &str, more: &str| {
                format!(
                    r#"{{"kind":"{kind}","model":"","unit":"chars","per_million":{per_million},"min_units":1,
                        "max_units":9000,"secs_per_unit":1.0,"start_s":1.0{more}}}"#
                )
            };
            let rows = [row("book", book, ""), row("dub", dub, more)].join(",");
            let text = format!(
                r#"{{"rev":3,"workers":{workers},"starter":300,"keep_days":7,"consent":1,"packs":[],"rows":[{rows}]}}"#
            );
            let (server, _asked) = once(200, &text);
            prices(&server).unwrap()
        }

        #[test]
        fn a_list_with_more_or_fewer_tiers_offers_those_the_app_has_names_for() {
            for (workers, per_million, offered) in [
                ("[1,3,8,16]", "[10000,20000,30000,40000]", vec![(0, 1, 80), (1, 3, 160), (2, 8, 240)]),
                ("[1,3]", "[10000,20000]", vec![(0, 1, 80), (1, 3, 160)]),
                ("[2]", "[10000]", vec![(0, 2, 80)]),
            ] {
                let prices = tiers(workers, per_million, per_million, "");
                let offers = prices.offers(Kind::Book, "zonos", &[500; 16]);
                let seen: Vec<_> = offers.iter().map(|o| (o.tier, o.workers, o.credits)).collect();
                assert_eq!(seen, offered, "{workers}");
            }
            let more = r#","cards":[1,1,2,4],"speed":[1.0,1.0,2.0,3.0]"#;
            let offers = tiers("[1,1,1,1]", "[1,1,1,1]", "[1,1,1,1]", more).offers(Kind::Dub, "", &[1_000]);
            assert_eq!(offers.iter().map(|o| (o.tier, o.cards)).collect::<Vec<_>>(), [(0, 1), (2, 2)]);
        }

        #[test]
        fn a_row_that_does_not_fit_the_tiers_is_skipped_and_the_others_are_kept() {
            for (dub, more) in [
                ("[1,2]", ""),
                ("[1,2,3,4]", ""),
                ("[]", ""),
                ("[1,2,3]", r#","cards":[1,2]"#),
                ("[1,2,3]", r#","speed":[1.0,2.0,3.0,4.0]"#),
                ("[1,2,3]", r#","base":[1,2]"#),
            ] {
                let prices = tiers("[1,3,8]", "[2,4,8]", dub, more);
                assert_eq!(prices.rows.iter().map(|row| row.kind).collect::<Vec<_>>(), [Kind::Book], "{dub} {more}");
            }
            let nine = "[1,1,1,1,1,1,1,1,1]";
            for workers in ["[]", nine] {
                let prices = tiers(workers, workers, workers, "");
                assert_eq!((prices.rows.len(), prices.rev), (0, 3), "{workers}");
            }
        }

        #[test]
        fn a_row_with_a_price_for_1000_units_is_refused() {
            let old = NEWER.replacen(r#""per_million":[170000,170000,170000]"#, r#""per_1000":[170,170,170]"#, 1);
            assert_ne!(old, NEWER);
            let (server, _asked) = once(200, &old);
            let kinds: Vec<_> = prices(&server).unwrap().rows.iter().map(|row| row.kind).collect();
            assert_eq!(kinds, [Kind::Book]);
        }

        #[test]
        fn only_a_failed_connection_is_offline() {
            assert!(balance("http://127.0.0.1:1", &proof()).unwrap_err().offline());
            let (server, _asked) = once(500, "");
            assert!(!balance(&server, &proof()).unwrap_err().offline());
            assert!(!Refused::Closed.offline());
        }

        #[test]
        fn each_refusal_is_told_apart() {
            for (status, body, refused) in [
                (403, r#"{"error":"not_active"}"#, Refused::NotActive),
                (403, r#"{"error":"revoked"}"#, Refused::Revoked),
                (400, r#"{"error":"not_a_licence"}"#, Refused::NotALicense),
                (402, r#"{"error":"no_credits","balance":5}"#, Refused::NoCredits { balance: 5 }),
                (409, r#"{"error":"price_changed"}"#, Refused::PriceChanged),
                (429, r#"{"error":"too_many"}"#, Refused::TooMany),
                (429, r#"{"error":"busy"}"#, Refused::Busy),
                (429, "<html><h1>429 Too Many Requests</h1></html>", Refused::Busy),
                (429, "", Refused::Busy),
                (503, r#"{"error":"closed"}"#, Refused::Closed),
                (503, r#"{"error":"no_machine"}"#, Refused::NoMachine),
                (404, r#"{"error":"not_found"}"#, Refused::NotFound),
            ] {
                let (server, _asked) = once(status, body);
                assert_eq!(balance(&server, &proof()), Err(refused), "{body}");
            }
        }

        #[test]
        fn an_answer_that_is_not_the_servers_own_is_no_refusal() {
            for (status, body) in [
                (400, r#"{"error":"bad_request"}"#),
                (402, r#"{"error":"no_credits"}"#),
                (403, "<html>"),
                (404, "<html>"),
                (500, r#"{"error":"failed"}"#),
                (503, "<html>"),
                (200, "<html>"),
            ] {
                let (server, _asked) = once(status, body);
                let answer = balance(&server, &proof());
                assert!(matches!(answer, Err(Refused::Unreachable(_))), "{status} {body}: {answer:?}");
            }
            for server in ["http://127.0.0.1:1", "http://192.0.2.1"] {
                assert!(matches!(balance(server, &proof()), Err(Refused::Unreachable(_))), "{server}");
                assert!(matches!(prices(server), Err(Refused::Unreachable(_))), "{server}");
            }
        }

        #[test]
        fn the_proof_is_the_license_file_and_this_computer() {
            let dir = tempfile::tempdir().unwrap();
            let store = Store::new(&dir.path().join("data"), &dir.path().join("config"));
            let key = ed25519_dalek::SigningKey::from_bytes(&[7; 32]);
            let keys = [key.verifying_key()];
            assert_eq!(proof_with(&store, &keys), None);
            assert!(!dir.path().join("config").exists(), "nothing is written");
            let license =
                License { v: 1, id: "lic-1".into(), number: 7, name: "Ada".into(), issued: "2026-12-16".into() };
            let text = seal(&license, &key);
            store.save_license(&text).unwrap();
            let device = store.device().unwrap();
            assert_eq!(proof_with(&store, &keys), Some(("lic-1".into(), Proof { v: V, license: text, device })));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn prices() -> Prices {
        Prices {
            rev: 1,
            workers: vec![1, 3, 8],
            starter: 300,
            keep_days: 7,
            consent: 1,
            rows: vec![
                Price {
                    kind: Kind::Book,
                    model: "zonos".into(),
                    unit: Unit::Chars,
                    per_million: vec![2_000, 4_000, 8_000],
                    base: vec![],
                    min_units: 2_000,
                    max_units: 20_000_000,
                    secs_per_unit: 0.0032,
                    start_s: 120.0,
                    cards: vec![],
                    speed: vec![],
                },
                Price {
                    kind: Kind::Dub,
                    model: String::new(),
                    unit: Unit::MediaSeconds,
                    per_million: vec![170_000, 170_000, 170_000],
                    base: vec![],
                    min_units: 60,
                    max_units: 14_400,
                    secs_per_unit: 1.0,
                    start_s: 120.0,
                    cards: vec![],
                    speed: vec![],
                },
            ],
            packs: vec![],
        }
    }

    fn with_train_cards() -> Prices {
        let mut prices = prices();
        prices.rows.push(Price {
            kind: Kind::Train,
            model: String::new(),
            unit: Unit::TrainSteps,
            per_million: vec![150_000, 260_000, 450_000],
            base: vec![],
            min_units: 1,
            max_units: 1_000_000,
            secs_per_unit: 1.72,
            start_s: 90.0,
            cards: vec![1, 2, 4],
            speed: vec![1.0, 1.8, 3.0],
        });
        prices
    }

    #[test]
    fn credits_round_up_and_are_never_zero() {
        assert_eq!(credits(0, 1, 1), 1);
        assert_eq!(credits(0, 1, 1_000_000), 1);
        assert_eq!(credits(0, 1, 1_000_001), 2);
        assert_eq!(credits(0, 170_000, 60), 11);
        assert_eq!(credits(0, 1, 0), 1);
        assert_eq!(credits(0, 0, 5_000), 0);
    }

    #[test]
    fn credits_of_a_large_job_do_not_wrap() {
        assert_eq!(credits(0, 8_000, 20_000_000), 160_000);
        assert_eq!(credits(0, u32::MAX, 1_000_000), u32::MAX);
        assert_eq!(credits(7, u32::MAX, 20_000_000), u32::MAX);
        assert_eq!(credits(u32::MAX, 1, u64::MAX), u32::MAX);
    }

    #[test]
    fn the_base_is_added_once_to_a_job_of_any_number_of_parts() {
        let mut prices = prices();
        prices.rows[0].base = vec![5, 9, 20];
        let credits =
            |parts: &[u64]| -> Vec<_> { prices.offers(Kind::Book, "zonos", parts).iter().map(|o| o.credits).collect() };
        assert_eq!(credits(&[56_000; 10]), [1_125, 2_249, 4_500]);
        assert_eq!(credits(&[2_000]), [9]);
    }

    #[test]
    fn a_base_is_read_and_written_and_left_out_when_there_is_none() {
        let without = serde_json::to_value(&prices().rows[0]).unwrap();
        assert_eq!(without.get("base"), None);
        assert_eq!(serde_json::from_value::<Price>(without.clone()).unwrap().base(1), 0);
        let mut with = without;
        with["base"] = serde_json::json!([5, 9, 20]);
        let row: Price = serde_json::from_value(with.clone()).unwrap();
        assert_eq!([0, 1, 2, 200].map(|tier| row.base(tier)), [5, 9, 20, 0]);
        assert_eq!(serde_json::to_value(&row).unwrap(), with);
    }

    #[test]
    fn split_puts_the_longest_part_first_into_the_lightest_group() {
        assert_eq!(split(&[5, 1, 1, 1, 4], 2), vec![vec![0, 2], vec![1, 3, 4]]);
        assert_eq!(split(&[3, 3], 8), vec![vec![0], vec![1]]);
        assert_eq!(split(&[], 3), Vec::<Vec<usize>>::new());
        assert_eq!(split(&[7, 2], 1), vec![vec![0, 1]]);
    }

    #[test]
    fn a_ten_chapter_book_has_three_offers() {
        let offers = prices().offers(Kind::Book, "zonos", &[56_000; 10]);
        let seen: Vec<_> = offers.iter().map(|o| (o.tier, o.workers, o.credits, o.about_s.round())).collect();
        assert_eq!(seen, vec![(0, 1, 1_120, 1_912.0), (1, 3, 2_240, 837.0), (2, 8, 4_480, 478.0)]);
        assert!(offers.iter().all(|o| o.cards == 1));
    }

    #[test]
    fn a_training_row_with_more_cards_has_an_offer_for_each_and_is_faster_by_its_measured_speed() {
        let offers = with_train_cards().offers(Kind::Train, "rvc", &[1_920]);
        let seen: Vec<_> = offers.iter().map(|o| (o.tier, o.workers, o.cards, o.credits, o.about_s.round())).collect();
        assert_eq!(seen, vec![(0, 1, 1, 288, 3_392.0), (1, 1, 2, 500, 1_925.0), (2, 1, 4, 864, 1_191.0)]);
    }

    #[test]
    fn a_row_without_cards_reads_as_one_card_at_one_speed() {
        let p: Price = serde_json::from_str(r#"{"kind":"dub","model":"","unit":"media_seconds","per_million":[170000,170000,170000],"min_units":60,"max_units":14400,"secs_per_unit":1.0,"start_s":90.0}"#).unwrap();
        assert_eq!([0, 1, 2, 200].map(|tier| (p.cards(tier), p.speed(tier))), [(1, 1.0); 4]);
        let mut prices = prices();
        prices.rows = vec![p];
        let offers = prices.offers(Kind::Dub, "", &[600; 8]);
        let seen: Vec<_> = offers.iter().map(|o| (o.tier, o.cards, o.about_s)).collect();
        assert_eq!(seen, [(0, 1, 4_890.0), (1, 1, 1_890.0), (2, 1, 690.0)]);
    }

    #[test]
    fn a_tier_past_the_end_of_a_shorter_list_has_one_card_at_one_speed() {
        let mut row = with_train_cards().rows.pop().unwrap();
        (row.cards, row.speed) = (vec![4, 2], vec![3.0]);
        assert_eq!([0, 1, 2].map(|tier| (row.cards(tier), row.speed(tier))), [(4, 3.0), (2, 1.0), (1, 1.0)]);
    }

    #[test]
    fn a_row_that_is_not_whole_has_no_offer_in_a_list_nobody_filtered() {
        let broken: [fn(&mut Prices); 7] = [
            |prices| prices.workers.clear(),
            |prices| prices.workers = vec![1; MAX_TIERS + 1],
            |prices| prices.rows[2].per_million.clear(),
            |prices| prices.rows[2].per_million.truncate(2),
            |prices| prices.rows[2].cards.truncate(2),
            |prices| prices.rows[2].speed.push(4.0),
            |prices| prices.rows[2].base = vec![5; 2],
        ];
        for (n, damage) in broken.iter().enumerate() {
            let mut prices = with_train_cards();
            damage(&mut prices);
            assert_eq!(prices.offers(Kind::Train, "rvc", &[1_920]), [], "{n}");
        }
    }

    #[test]
    fn tiers_that_use_the_same_workers_are_offered_once_at_the_lower_price() {
        let two = prices().offers(Kind::Book, "zonos", &[56_000, 56_000]);
        assert_eq!(two.iter().map(|o| (o.tier, o.workers)).collect::<Vec<_>>(), vec![(0, 1), (1, 2)]);
        assert_eq!(prices().offers(Kind::Dub, "dots", &[600]).len(), 1);
    }

    #[test]
    fn a_job_outside_the_limits_or_without_a_row_has_no_offer() {
        assert!(prices().offers(Kind::Book, "zonos", &[1_999]).is_empty());
        assert!(prices().offers(Kind::Book, "zonos", &[20_000_001]).is_empty());
        assert!(prices().offers(Kind::Speak, "zonos", &[5_000]).is_empty());
        assert!(prices().offers(Kind::Book, "omnivoice", &[5_000]).is_empty());
    }

    #[test]
    fn the_row_of_the_model_goes_before_the_row_for_every_model() {
        let mut prices = prices();
        let every = Price { model: String::new(), ..prices.rows[0].clone() };
        prices.rows.insert(0, every);
        assert_eq!(prices.row(Kind::Book, "zonos").unwrap().model, "zonos");
        assert_eq!(prices.row(Kind::Book, "dots").unwrap().model, "");
    }

    #[test]
    fn a_recipe_with_only_what_every_kind_has_reads() {
        let text = r#"{"kind":"train","params":{"steps":5},"voices":[{"id":"v","file":"v.zip"}]}"#;
        let recipe: Recipe = serde_json::from_str(text).unwrap();
        assert_eq!((recipe.kind, &recipe.params["steps"]), (Kind::Train, &serde_json::json!(5)));
        assert_eq!(recipe.voices, vec![VoiceIn { id: "v".into(), file: "v.zip".into() }]);
        assert!(recipe.texts.is_empty() && recipe.chapters.is_empty() && recipe.dataset.is_empty());
        assert_eq!(recipe.media, None);
    }

    #[test]
    fn a_new_job_reads_as_the_design_writes_it() {
        let text = r#"{"v":1,"licence":"L","device":"d","ref":"r","kind":"book","model":"zonos","tier":2,
                   "parts":[10,20],"credits":1,"rev":3,"language":"en","files":[{"name":"recipe.json","bytes":9}]}"#;
        let job: NewJob = serde_json::from_str(text).unwrap();
        assert_eq!((job.proof.device.as_str(), job.r#ref.as_str(), job.kind, job.tier), ("d", "r", Kind::Book, 2));
        let end: End = serde_json::from_str(r#"{"end":"failed","code":"no_memory","message":"m"}"#).unwrap();
        assert_eq!(end, End::Failed { code: "no_memory".into(), message: "m".into() });
    }

    #[test]
    fn parts_whose_sum_does_not_fit_have_no_offer() {
        assert!(prices().offers(Kind::Book, "zonos", &[u64::MAX, 5_001]).is_empty());
    }

    fn reads_and_writes<T: serde::de::DeserializeOwned + Serialize + PartialEq + std::fmt::Debug>(
        text: &str,
        value: T,
    ) {
        assert_eq!(serde_json::from_str::<T>(text).unwrap(), value);
        let fields: serde_json::Value = serde_json::from_str(text).unwrap();
        assert_eq!(serde_json::to_value(&value).unwrap(), fields);
    }

    #[test]
    fn a_created_job_reads_and_writes_as_the_design_writes_it() {
        reads_and_writes(
            r#"{"job":"j","balance":-3,"uploads":[{"name":"recipe.json","url":"https://x/r"}]}"#,
            Created {
                job: "j".into(),
                balance: -3,
                uploads: vec![Link { name: "recipe.json".into(), url: "https://x/r".into() }],
            },
        );
    }

    #[test]
    fn a_balance_reads_and_writes_as_the_design_writes_it() {
        let balance = |wait_of: &[(&str, &[u32])]| Balance {
            credits: 7,
            wait_s: vec![0, 600],
            wait_of: wait_of.iter().map(|(model, waits)| (model.to_string(), waits.to_vec())).collect(),
            supply: None,
            supply_of: BTreeMap::new(),
        };
        reads_and_writes(r#"{"credits":7,"wait_s":[0,600]}"#, balance(&[]));
        let own = balance(&[("big", &[240, 900]), ("silent", &[])]);
        reads_and_writes(r#"{"credits":7,"wait_s":[0,600],"wait_of":{"big":[240,900],"silent":[]}}"#, own.clone());
        assert_eq!(own.waits("zonos"), [0, 600]);
        assert_eq!(own.waits("big"), [240, 900]);
        assert!(own.waits("silent").is_empty());
        let old: Balance = serde_json::from_str(r#"{"credits":7}"#).unwrap();
        assert!(old.wait_s.is_empty() && old.wait_of.is_empty() && old.waits("big").is_empty());
    }

    #[test]
    fn a_balance_tells_what_each_endpoint_can_give() {
        let some = |workers, usual_s| Some(Supply { workers, usual_s });
        let told = Balance {
            credits: 300,
            wait_s: vec![0, 720, 720],
            wait_of: [("zonos_small".to_owned(), vec![0, 0, 0]), ("silent".to_owned(), vec![])].into(),
            supply: some(3, None),
            supply_of: [("zonos_small".to_owned(), Supply { workers: 0, usual_s: Some(740) })].into(),
        };
        reads_and_writes(
            r#"{"credits":300,"wait_s":[0,720,720],"wait_of":{"silent":[],"zonos_small":[0,0,0]},
                "supply":{"workers":3},"supply_of":{"zonos_small":{"workers":0,"usual_s":740}}}"#,
            told.clone(),
        );
        assert_eq!(told.supply("zonos"), some(3, None));
        assert_eq!(told.supply("zonos_small"), some(0, Some(740)));
        assert_eq!(told.supply("silent"), None, "never that of the others");
        let old: Balance = serde_json::from_str(r#"{"credits":7,"wait_s":[0],"wait_of":{"big":[0]}}"#).unwrap();
        assert_eq!((old.supply("zonos"), old.supply("big")), (None, None));
    }

    #[test]
    fn a_starting_view_tells_what_there_was_at_the_send() {
        let text = |supply: &str| {
            format!(
                r#"{{"job":"j","seq":3,"state":"starting","pct":0.0,"about_s":null,{supply}"results":[],"charged":0,
                    "returned":0,"balance":5,"error":null,"keep_until":null,"next":0,"more":false}}"#
            )
        };
        let supply = |text: &str| {
            let view: View = serde_json::from_str(text).unwrap();
            assert_eq!(serde_json::to_value(&view).unwrap(), serde_json::from_str::<serde_json::Value>(text).unwrap());
            view.supply
        };
        assert_eq!(supply(&text(r#""supply":{"workers":0},"#)), Some(Supply { workers: 0, usual_s: None }));
        assert_eq!(supply(&text("")), None);
    }

    #[test]
    fn a_view_reads_and_writes_as_the_design_writes_it() {
        reads_and_writes(
            r#"{"job":"j","seq":4,"state":"failed","pct":0.5,"about_s":90.0,
                "results":[{"name":"1.wav","url":"https://x/1","bytes":9,"sha256":"ab","index":1}],
                "charged":20,"returned":10,"balance":5,"error":{"code":"no_memory","message":"m"},
                "keep_until":"2026-12-29T00:00:00Z","next":7,"more":true}"#,
            View {
                job: "j".into(),
                seq: 4,
                state: State::Failed,
                pct: 0.5,
                about_s: Some(90.0),
                wait_s: None,
                supply: None,
                results: vec![Made {
                    name: "1.wav".into(),
                    url: "https://x/1".into(),
                    bytes: 9,
                    sha256: "ab".into(),
                    index: Some(1),
                }],
                charged: 20,
                returned: 10,
                balance: 5,
                error: Some(Fault { code: "no_memory".into(), message: "m".into() }),
                keep_until: Some("2026-12-29T00:00:00Z".into()),
                next: 7,
                more: true,
            },
        );
        let without_pages = r#"{"job":"j","seq":4,"state":"making","pct":0.5,"about_s":null,"results":[],"charged":20,
                "returned":0,"balance":5,"error":null,"keep_until":null}"#;
        let view: View = serde_json::from_str(without_pages).unwrap();
        assert_eq!((view.next, view.more), (0, false));
    }

    #[test]
    fn a_view_in_a_state_of_a_newer_server_does_not_hide_the_others() {
        let view = |job: &str, state: &str| {
            format!(
                r#"{{"job":"{job}","seq":4,"state":"{state}","pct":0.5,"about_s":null,"results":[],"charged":20,
                    "returned":0,"balance":5,"error":null,"keep_until":null}}"#
            )
        };
        let text = format!("[{},{},{}]", view("a", "done"), view("b", "paused"), view("c", "making"));
        let views: Vec<View> = serde_json::from_str(&text).unwrap();
        let seen: Vec<_> = views.iter().map(|view| (view.job.as_str(), view.state)).collect();
        assert_eq!(seen, [("a", State::Done), ("b", State::Unknown), ("c", State::Making)]);
        assert!(serde_json::to_string(&views[1]).is_err(), "a server cannot send it");
    }

    #[test]
    fn a_work_reads_and_writes_as_the_design_writes_it() {
        reads_and_writes(
            r#"{"job":"j","part":2,"kind":"book","model":"zonos","number":427193,"language":"en","indexes":[0,3],"units":[10,20],
                "inputs":[{"name":"recipe.json","url":"https://x/r"}],"deadline_s":3600}"#,
            Work {
                job: "j".into(),
                part: 2,
                kind: Kind::Book,
                model: "zonos".into(),
                number: 427193,
                language: "en".into(),
                indexes: vec![0, 3],
                units: vec![10, 20],
                inputs: vec![Link { name: "recipe.json".into(), url: "https://x/r".into() }],
                deadline_s: 3600,
            },
        );
        let without_model = r#"{"job":"j","part":2,"kind":"book","number":427193,"language":"en","indexes":[0],
                "units":[10],"inputs":[],"deadline_s":3600}"#;
        assert_eq!(serde_json::from_str::<Work>(without_model).unwrap().model, "");
    }

    #[test]
    fn a_report_reads_and_writes_as_the_design_writes_it() {
        reads_and_writes(
            r#"{"pct":1.0,"delivered":[{"name":"1.wav","bytes":9,"sha256":"ab","index":null}],
                "end":{"end":"done","work_s":2.5,"audio_s":60.0}}"#,
            Report {
                pct: 1.0,
                delivered: vec![Delivered { name: "1.wav".into(), bytes: 9, sha256: "ab".into(), index: None }],
                end: Some(End::Done { work_s: 2.5, audio_s: 60.0 }),
            },
        );
    }

    #[test]
    fn a_job_ref_reads_and_writes_as_the_design_writes_it() {
        let text = r#"{"v":1,"licence":"L","device":"d","job":"j"}"#;
        let body: JobRef = serde_json::from_str(text).unwrap();
        let proof = Proof { v: 1, license: "L".into(), device: "d".into() };
        assert_eq!(body, JobRef { proof, job: "j".into() });
        assert_eq!(serde_json::to_string(&body).unwrap(), text);
    }

    #[test]
    fn a_wait_reads_and_writes_as_the_design_writes_it() {
        let text = r#"{"v":1,"licence":"L","device":"d","seen":[{"job":"j","seq":4,"after":500}]}"#;
        let body: Wait = serde_json::from_str(text).unwrap();
        let proof = Proof { v: 1, license: "L".into(), device: "d".into() };
        assert_eq!(body, Wait { proof, seen: vec![Seen { job: "j".into(), seq: 4, after: 500 }] });
        assert_eq!(serde_json::to_string(&body).unwrap(), text);
        let from_the_start: Seen = serde_json::from_str(r#"{"job":"j","seq":4}"#).unwrap();
        assert_eq!(from_the_start.after, 0);
    }

    fn recipe(kind: Kind) -> Recipe {
        Recipe {
            kind,
            params: serde_json::json!({}),
            voices: vec![],
            texts: vec![],
            chapters: vec![],
            media: None,
            dataset: vec![],
        }
    }

    fn book(chapters: Vec<Vec<u32>>) -> Recipe {
        let params = serde_json::json!({
            "chapters": [{"title": "One", "text": "abcd"}, {"title": "Two", "text": "ef"}],
        });
        Recipe { params, chapters, ..recipe(Kind::Book) }
    }

    #[test]
    fn a_speak_recipe_measures_each_text() {
        let speak = Recipe { texts: vec!["ab".into(), "héllo".into()], ..recipe(Kind::Speak) };
        assert_eq!(text_units(&speak), Some(vec![2, 5]));
    }

    #[test]
    fn a_book_measures_its_chapters_with_their_titles() {
        let mut each = book(vec![vec![0], vec![1]]);
        assert_eq!(text_units(&each), Some(vec![7, 5]));
        each.params["read_titles"] = false.into();
        assert_eq!(text_units(&each), Some(vec![4, 2]));
        assert_eq!(text_units(&book(vec![vec![0, 1]])), Some(vec![12]));
    }

    #[test]
    fn a_part_that_measures_nothing_or_points_nowhere_has_no_size() {
        assert_eq!(text_units(&Recipe { texts: vec![String::new()], ..recipe(Kind::Speak) }), None);
        assert_eq!(text_units(&book(vec![vec![5]])), None);
    }

    #[test]
    fn redub_and_training_are_not_measured_from_text() {
        for kind in [Kind::Dub, Kind::Train] {
            assert_eq!(text_units(&Recipe { kind, texts: vec!["ab".into()], ..book(vec![vec![0]]) }), None);
        }
    }

    #[test]
    fn media_units_round_up() {
        assert_eq!([60.0, 60.01, 0.2, 0.0].map(media_units), [60, 61, 1, 1]);
    }

    #[test]
    fn train_units_are_minutes_times_epochs_rounded_up() {
        assert_eq!(train_units(384_000, 300), 1_920);
        assert_eq!(train_units(384_001, 300), 1_921);
        assert_eq!(train_units(1, 1), 1);
        assert_eq!(train_units(0, 1), 1);
    }

    #[test]
    fn wav_ms_reads_the_header() {
        let chunk = |id: &[u8; 4], says: u32, body: &[u8]| [id, says.to_le_bytes().as_slice(), body].concat();
        let mut fmt = [1_u16, 1].map(u16::to_le_bytes).concat();
        fmt.extend([44_100_u32, 88_200].map(u32::to_le_bytes).concat());
        fmt.extend([2_u16, 16].map(u16::to_le_bytes).concat());
        let (fmt, note) = (chunk(b"fmt ", 16, &fmt), chunk(b"LIST", 3, b"abc\0"));
        let data = |bytes: usize| chunk(b"data", bytes as u32, &vec![0; bytes]);
        let file = tempfile::NamedTempFile::new().unwrap();
        let ms = |chunks: &[&[u8]]| {
            let body = [b"WAVE".as_slice(), &chunks.concat()].concat();
            std::fs::write(file.path(), chunk(b"RIFF", body.len() as u32, &body)).unwrap();
            wav_ms(file.path()).ok()
        };
        assert_eq!(ms(&[&fmt, &data(88_200)]), Some(1_000));
        assert_eq!(ms(&[&note, &fmt, &note, &data(88_286), &note]), Some(1_000));
        assert_eq!(ms(&[&fmt, &chunk(b"data", u32::MAX, &[0; 44_100])]), Some(500));
        assert_eq!(ms(&[&data(88_200)]), None);
        assert_eq!(ms(&[&fmt]), None);
        assert_eq!(ms(&[&fmt, &data(0)]), None);
        assert_eq!(ms(&[&fmt, &chunk(b"data", 0, &[0; 88_200])]), None);
        std::fs::write(file.path(), "no WAV").unwrap();
        assert!(wav_ms(file.path()).is_err());
    }
}
