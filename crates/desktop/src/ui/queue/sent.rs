use super::{Item, Status};
use serde_json::Value;

const KIND: &str = "cloud";

/// An item in the cloud as the queue's file has it: `makes` is what it makes, and `after` the id of the item before it.
/// `None` for one that is made here.
pub(super) fn line(item: &Item, after: Option<u64>) -> Option<Value> {
    item.away.as_ref()?;
    let mut line = serde_json::to_value(item).ok()?;
    line["makes"] = line["kind"].take();
    line["kind"] = KIND.into();
    line["after"] = after.unwrap_or(0).into();
    Some(line)
}

/// `None` for an item of another kind, and for one that this version cannot follow.
pub(super) fn read(line: &str) -> Option<(Item, Option<u64>)> {
    let mut line: Value = serde_json::from_str(line).ok()?;
    if line.get("kind")? != KIND {
        return None;
    }
    let after = line.get("after").and_then(Value::as_u64);
    line["kind"] = line.get_mut("makes")?.take();
    let item: Item = serde_json::from_value(line).ok()?;
    (item.away.is_some() && item.status != Status::Paused).then_some((item, after))
}

#[cfg(test)]
mod tests {
    use super::super::books::tests::book;
    use super::super::store::{self, Folder, Place};
    use super::super::tests::{away, new};
    use super::super::{Kind, New, QueueState};
    use super::*;
    use serde::{Deserialize, Serialize};
    use serde_json::json;
    use serde_json::value::RawValue;

    const KINDS: [(Kind, &str); 4] =
        [(Kind::Speak, "speak"), (Kind::Book, "book"), (Kind::Train, "train"), (Kind::Dub, "dub")];

    /// A cloud item of each kind among a text and a book of this computer.
    fn mixed() -> QueueState {
        let mut q = QueueState::default();
        q.add(away(Kind::Speak, "speak"), 1.0);
        q.add(new("a"), 2.0);
        q.add(away(Kind::Book, "book"), 3.0);
        q.put_book(book("B"), 4.0);
        q.add(away(Kind::Train, "train"), 5.0);
        q.add(away(Kind::Dub, "dub"), 6.0);
        q.add(new("c"), 7.0);
        q
    }

    fn saved(folder: &Folder, q: &QueueState) -> Value {
        store::save(&Place::new(folder.path(), false), q.file()).unwrap();
        serde_json::from_str(&folder.path().read_to_string().unwrap()).unwrap()
    }

    fn load(folder: &Folder) -> QueueState {
        let mut q = QueueState::default();
        q.load(store::open(&folder.path(), "stopped").0.unwrap());
        q
    }

    fn names(q: &QueueState) -> Vec<&str> {
        q.items.iter().map(|i| i.text.as_str()).collect()
    }

    #[test]
    fn each_kind_comes_back_in_its_place_from_a_file_of_version_one() {
        let folder = Folder::new("cloud-kinds");
        let q = mixed();
        let file = saved(&folder, &q);
        assert_eq!((&file["version"], &file["next_id"]), (&json!(1), &json!(8)));
        let of = |key: &str| -> Vec<Value> {
            file["items"].as_array().unwrap().iter().map(|i| i.get(key).cloned().unwrap_or_default()).collect()
        };
        assert_eq!(of("kind"), ["speak", "speak", "cloud", "cloud", "book", "cloud", "cloud"]);
        let of_cloud = |key: &str| -> Vec<Value> { [2, 3, 5, 6].map(|at| of(key)[at].clone()).into() };
        assert_eq!(of_cloud("makes"), KINDS.map(|(_, name)| json!(name)));
        assert_eq!(of_cloud("after"), [json!(0), json!(2), json!(4), json!(5)]);
        let back = load(&folder);
        assert_eq!(names(&back), ["speak", "a", "book", "B", "train", "dub", "c"]);
        let sent = |q: &QueueState| q.items.iter().filter(|i| i.away.is_some()).cloned().collect::<Vec<_>>();
        assert_eq!(sent(&back), sent(&q));
    }

    #[test]
    fn a_screen_finds_its_newest_job_also_after_a_restart() {
        let folder = Folder::new("cloud-sent");
        let mut q = mixed();
        let old = q.add(away(Kind::Speak, "old"), 8.0);
        let new = q.add(away(Kind::Speak, "new"), 9.0);
        q.make_next(old);
        saved(&folder, &q);
        let mut q = load(&folder);
        let sent = |q: &QueueState| KINDS.map(|(kind, _)| q.sent(kind).map(|item| item.text.clone()));
        assert_eq!(sent(&q), ["new", "book", "train", "dub"].map(|name| Some(name.to_owned())));
        q.failed(new, "no card".into());
        assert_eq!(q.sent(Kind::Speak).map(|item| item.id), Some(old), "it goes on");
        for id in q.items.iter().filter(|i| i.made_elsewhere()).map(|i| i.id).collect::<Vec<_>>() {
            q.stopped(id);
        }
        assert_eq!(q.sent(Kind::Speak).map(|item| item.id), Some(new));
        assert!(q.sent(Kind::Dub).is_none());
        q.add(super::super::tests::new("here"), 10.0);
        assert!(q.sent(Kind::Speak).is_none());
    }

    /// The items as the reader of the versions without a cloud parts them: its texts and books, and what it writes back
    /// after them.
    fn parted_by_the_released(items: Vec<Box<RawValue>>) -> (Vec<Box<RawValue>>, Vec<Box<RawValue>>) {
        #[derive(Default, Deserialize)]
        #[serde(rename_all = "snake_case")]
        enum Kind {
            #[default]
            Speak,
            Book,
        }
        #[derive(Deserialize)]
        struct Known {
            #[serde(default)]
            kind: Kind,
        }
        items.into_iter().partition(|raw| match serde_json::from_str::<Known>(raw.get()).map(|known| known.kind) {
            Ok(Kind::Speak) => serde_json::from_str::<Item>(raw.get()).is_ok(),
            Ok(Kind::Book) => serde_json::from_str::<super::super::books::Line>(raw.get()).is_ok(),
            Err(_) => false,
        })
    }

    #[test]
    fn a_released_version_keeps_every_cloud_item_and_loses_nothing() {
        #[derive(Serialize, Deserialize)]
        struct File {
            version: u32,
            paused: bool,
            next_id: u64,
            items: Vec<Box<RawValue>>,
        }
        let folder = Folder::new("cloud-released");
        let q = mixed();
        saved(&folder, &q);
        let mut file: File = serde_json::from_str(&folder.path().read_to_string().unwrap()).unwrap();
        let (mut known, kept) = parted_by_the_released(file.items);
        assert_eq!((file.version, known.len(), kept.len()), (1, 3, 4));
        assert!(known.iter().all(|raw| !raw.get().contains("away") && !raw.get().contains("makes")));
        let ids = kept.iter().map(|raw| serde_json::from_str::<Value>(raw.get()).unwrap()["id"].as_u64().unwrap());
        assert!(ids.max() < Some(file.next_id));
        // It takes the text "a" out of the list, so what followed that goes by when it was added.
        known.remove(0);
        file.items = known.into_iter().chain(kept).collect();
        folder.write(&serde_json::to_string(&file).unwrap());
        let back = load(&folder);
        assert_eq!(names(&back), ["speak", "book", "B", "train", "dub", "c"]);
        for item in q.items.iter().filter(|i| i.away.is_some()) {
            assert_eq!(back.get(item.id), Some(item));
        }
    }

    #[test]
    fn a_file_of_an_unreleased_build_is_read_and_written_as_version_one() {
        let folder = Folder::new("cloud-trial");
        let items = mixed().items.into_iter().filter(|i| i.book.is_none()).collect::<Vec<_>>();
        let old = |version: u32| json!({ "version": version, "paused": false, "next_id": 8, "items": items });
        folder.write(&old(2).to_string());
        let back = load(&folder);
        assert_eq!(names(&back), ["speak", "a", "book", "train", "dub", "c"]);
        assert_eq!(saved(&folder, &back)["version"], 1);
        assert_eq!(names(&load(&folder)), names(&back));
        folder.write(&old(1).to_string());
        assert_eq!(names(&load(&folder)), ["a", "c"], "no version one has such items");
    }

    #[test]
    fn a_cloud_item_keeps_its_id_when_another_item_has_it_too() {
        let folder = Folder::new("cloud-twice");
        let mut file = saved(&folder, &mixed());
        for line in file["items"].as_array_mut().unwrap() {
            if ["a", "train"].contains(&line["text"].as_str().unwrap()) {
                line["id"] = 5.into();
            }
        }
        folder.write(&file.to_string());
        let back = load(&folder);
        let id = |name: &str| back.items.iter().find(|i| i.text == name).unwrap().id;
        assert_eq!((id("train"), id("a"), back.file().next_id), (5, 8, 9));
    }

    #[test]
    fn a_line_that_cannot_be_followed_is_kept_as_it_is() {
        let folder = Folder::new("cloud-later");
        let q = mixed();
        let changes: [fn(&mut Value); 4] = [
            |line| line["makes"] = "song".into(),
            |line| line["away"] = Value::Null,
            |line| line["status"] = "paused".into(),
            |line| drop(line.as_object_mut().unwrap().remove("makes")),
        ];
        for change in changes {
            let mut file = saved(&folder, &q);
            change(&mut file["items"][6]);
            folder.write(&file.to_string());
            let back = load(&folder);
            assert_eq!(names(&back), ["speak", "a", "book", "B", "train", "c"]);
            assert_eq!(saved(&folder, &back)["items"][6], file["items"][6]);
        }
    }

    #[test]
    fn the_paths_of_a_cloud_item_go_with_the_data_folder() {
        let (from, to) = (Folder::new("cloud-from"), Folder::new("cloud-to"));
        let mut q = QueueState::default();
        let source = |folder: &Folder| folder.dir().join("outputs/film.mp4").to_string_lossy().into_owned();
        let id = q.add(New { params: json!({ "path": source(&from) }), ..away(Kind::Dub, "dub") }, 1.0);
        q.kept_in(id, Some(from.dir().join("outputs/dub").to_path_buf()));
        let line = saved(&from, &q)["items"][0].clone();
        assert_eq!((&line["path"], &line["params"]["path"]), (&json!("outputs/dub"), &json!("outputs/film.mp4")));
        from.path().copy(&to.path()).unwrap();
        let back = load(&to);
        let item = back.get(id).unwrap();
        assert_eq!(item.path.as_deref(), Some(&*to.dir().join("outputs/dub").to_path_buf()));
        assert_eq!(item.params["path"], source(&to));
    }
}
