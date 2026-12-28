use mimvox_engine_client::protocol::EngineError;
use serde_json::Value;

use crate::hub::Reply;

/// A book of this computer whose chapters another engine makes for the program that owns the line.
#[derive(Clone, Debug, PartialEq)]
pub struct AwayBook {
    pub id: String,
    /// The `ref` it was started with.
    pub reference: Option<String>,
}

/// The `reason` of a job that waits for such a book, and what it says.
pub(crate) const CLOUD: &str = "cloud";
pub(crate) const CLOUD_SAID: &str = "The cloud is reading this book for the app. Its chapters are not read here until \
                                     that ends or is cancelled in the app.";

pub(crate) fn refused() -> EngineError {
    let mut error = EngineError::new("busy", CLOUD_SAID);
    error.reason = Some(CLOUD.into());
    error
}

/// The book that a request reads or drops chapters of.
#[derive(Clone, Debug, PartialEq)]
pub(crate) enum Reads {
    Id(String),
    Ref(String),
}

impl Reads {
    pub(crate) fn of(method: &str, params: &Value) -> Option<Self> {
        let text = |key: &str| params[key].as_str().map(str::to_owned);
        match method {
            "book.resume" | "book.reread" => text("id").map(Self::Id),
            "book.start" => text("ref").map(Self::Ref),
            _ => None,
        }
    }

    /// The engine's answer names the book.
    pub(crate) fn known(self, result: &Reply) -> Self {
        result.as_ref().ok().and_then(|answer| answer["id"].as_str()).map_or(self, |id| Self::Id(id.to_owned()))
    }

    pub(crate) fn is(&self, book: &AwayBook) -> bool {
        match self {
            Self::Id(id) => *id == book.id,
            Self::Ref(reference) => book.reference.as_ref() == Some(reference),
        }
    }
}
