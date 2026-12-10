use mimvox_paths::{Problem, rules};
use serde_json::Value;

const CASES: &str = include_str!("../../../tools/setup/path_cases.json");

fn all() -> Value {
    serde_json::from_str(CASES).unwrap()
}

fn section(name: &str) -> Vec<Value> {
    all()[name].as_array().unwrap().clone()
}

fn expected(case: &Value, field: &str) -> Result<Value, String> {
    match case.get("problem") {
        Some(key) => Err(key.as_str().unwrap().to_owned()),
        None => Ok(case[field].clone()),
    }
}

fn got<T: Into<Value>>(result: Result<T, Problem>) -> Result<Value, String> {
    result.map(Into::into).map_err(|problem| problem.key().to_owned())
}

fn windows(case: &Value) -> bool {
    case["windows"].as_bool().unwrap()
}

fn input(case: &Value) -> &str {
    case["input"].as_str().unwrap()
}

#[test]
fn the_keys_are_those_of_the_cases_file() {
    let keys: Vec<Value> = Problem::ALL.iter().map(|problem| problem.key().into()).collect();
    assert_eq!(keys, section("keys"));
}

#[test]
fn plain() {
    for case in section("plain") {
        assert_eq!(got(rules::plain(input(&case), windows(&case))), expected(&case, "path"), "{case}");
    }
}

#[test]
fn clean() {
    let homes = all()["home"].clone();
    for case in section("clean") {
        let windows = windows(&case);
        let home = homes[if windows { "windows" } else { "posix" }].as_str();
        assert_eq!(got(rules::clean(input(&case), home, windows)), expected(&case, "path"), "{case}");
        if let Some(path) = case.get("path").and_then(Value::as_str) {
            assert_eq!(rules::clean(path, None, windows).as_deref(), Ok(path), "{case}");
            assert_eq!(got(rules::uri(path, windows)), Ok(case["uri"].clone()), "{case}");
        }
    }
}

#[test]
fn uri() {
    for case in section("uri") {
        assert_eq!(got(rules::uri(input(&case), windows(&case))), expected(&case, "uri"), "{case}");
    }
}

#[test]
fn env_list() {
    for case in section("env_list") {
        let paths: Vec<&str> = case["paths"].as_array().unwrap().iter().map(|path| path.as_str().unwrap()).collect();
        let existing = case.get("existing").and_then(Value::as_str);
        assert_eq!(got(rules::env_list(&paths, existing, windows(&case))), expected(&case, "value"), "{case}");
    }
}

#[test]
fn check_length() {
    for case in section("check_length") {
        let limit = usize::try_from(case["limit"].as_u64().unwrap()).unwrap();
        assert_eq!(got(rules::check_length(input(&case), limit)), expected(&case, "value"), "{case}");
    }
}

#[test]
fn a_folder_name_by_the_rules_of_each_system() {
    for entry in section("names") {
        for (windows, root, system) in [(true, r"D:\data\", "windows"), (false, "/data/", "posix")] {
            let separator = if windows { '\\' } else { '/' };
            let typed = format!("{root}{}{separator}runtime", entry["name"].as_str().unwrap());
            let wanted = match entry[system].as_str() {
                Some(key) => Err(key.to_owned()),
                None => Ok(Value::from(typed.clone())),
            };
            assert_eq!(got(rules::clean(&typed, None, windows)), wanted, "{entry}");
        }
    }
}
