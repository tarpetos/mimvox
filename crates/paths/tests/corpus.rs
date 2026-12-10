//! The seeded inputs of `corpus` in the cases file, which `engine/tests/test_path_properties.py` draws too: both
//! must give the digests written there, so the two languages answer every one of these inputs alike.

use mimvox_paths::{Problem, rules};
use serde_json::{Map, Value};

const CASES: &str = include_str!("../../../engine/tests/path_cases.json");

struct Draw(u64);

impl Draw {
    fn next(&mut self) -> usize {
        self.0 = self.0.wrapping_mul(6_364_136_223_846_793_005).wrapping_add(1_442_695_040_888_963_407);
        usize::try_from(self.0 >> 33).unwrap()
    }

    fn text(&mut self, tokens: &[String], longest: usize) -> String {
        let count = self.next() % longest;
        (0..count).map(|_| tokens[self.next() % tokens.len()].as_str()).collect()
    }
}

/// `zlib.crc32(bytes, state)` of Python.
struct Crc([u32; 256]);

impl Crc {
    fn new() -> Self {
        let mut table = [0u32; 256];
        for (index, entry) in table.iter_mut().enumerate() {
            let mut value = u32::try_from(index).unwrap();
            for _ in 0..8 {
                value = if value & 1 == 1 { (value >> 1) ^ 0xEDB8_8320 } else { value >> 1 };
            }
            *entry = value;
        }
        Self(table)
    }

    fn add(&self, state: u32, bytes: &[u8]) -> u32 {
        !bytes.iter().fold(!state, |sum, byte| self.0[usize::from((sum as u8) ^ byte)] ^ (sum >> 8))
    }
}

fn record(answer: Result<String, Problem>) -> Vec<u8> {
    let (sign, text) = match answer {
        Ok(text) => (b'+', text),
        Err(problem) => (b'-', problem.key().to_owned()),
    };
    let mut bytes = vec![sign];
    bytes.extend_from_slice(text.as_bytes());
    bytes.push(0xFF);
    bytes
}

fn entries(found: Vec<String>) -> Vec<u8> {
    let mut bytes = vec![b'+'];
    bytes.extend_from_slice(&found.iter().map(|entry| entry.as_bytes()).collect::<Vec<_>>().join(&0xFE));
    bytes.push(0xFF);
    bytes
}

fn done(answer: Result<(), Problem>) -> Vec<u8> {
    record(answer.map(|()| String::new()))
}

#[test]
fn the_corpus_gives_what_the_python_module_gives() {
    let cases: Value = serde_json::from_str(CASES).unwrap();
    let corpus = &cases["corpus"];
    let number = |name: &str| usize::try_from(corpus[name].as_u64().unwrap()).unwrap();
    let tokens: Vec<String> =
        corpus["tokens"].as_array().unwrap().iter().map(|token| token.as_str().unwrap().to_owned()).collect();
    let crc = Crc::new();
    let mut draw = Draw(corpus["seed"].as_u64().unwrap());
    let mut inputs = 0u32;
    let mut found = [Map::new(), Map::new()];
    for _ in 0..number("count") {
        let first = draw.text(&tokens, number("longest"));
        let second = draw.text(&tokens, number("longest"));
        let limit = draw.next() % number("limit");
        for part in [first.as_bytes(), second.as_bytes(), limit.to_string().as_bytes()] {
            inputs = crc.add(crc.add(inputs, part), &[0xFF]);
        }
        for (windows, system) in [(true, "windows"), (false, "posix")] {
            let home = cases["home"][system].as_str();
            let base = corpus["base"][system].as_str();
            let answers = [
                ("plain", record(rules::plain(&first, windows))),
                ("normal", record(rules::normal(&first, windows))),
                ("clean", record(rules::clean(&first, home, windows))),
                ("exact", record(rules::exact(&first, home, None, windows))),
                ("exact_from", record(rules::exact(&first, home, base, windows))),
                ("uri", record(rules::uri(&first, windows))),
                ("long", record(rules::long(&first, windows))),
                ("env_list", record(rules::env_list(&[&first, &second], None, windows))),
                ("env_list_existing", record(rules::env_list(&[&first], Some(&second), windows))),
                ("env_entries", entries(rules::env_entries(&first, windows))),
                ("check_length", done(rules::check_length(&first, limit))),
                ("check_separator", done(rules::check_separator(&first, windows))),
            ];
            let seen = &mut found[usize::from(!windows)];
            for (name, bytes) in answers {
                let before = seen.get(name).and_then(Value::as_u64).unwrap_or_default();
                seen.insert(name.to_owned(), crc.add(u32::try_from(before).unwrap(), &bytes).into());
            }
        }
    }
    let [windows, posix] = found;
    let digests = serde_json::json!({"inputs": inputs, "windows": windows, "posix": posix});
    assert_eq!(digests, corpus["digests"], "the Rust crate and pathrules.py answer some input differently");
}
