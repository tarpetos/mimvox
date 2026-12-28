"""An engine with one slot, whose jobs end only when a test says so. The ``text`` of a job tells how it starts."""

import itertools
import json
import os
import sys
import threading
from pathlib import Path

ENDS = {
    "tts.generate": "tts.done",
    "book.start": "book.done",
    "book.resume": "book.done",
    "train.start": "train.done",
    "redub.transcribe": "redub.transcript",
}
VOICE = {"id": "v1", "name": "One", "language": "en"}

data = Path(sys.argv[sys.argv.index("--data-dir") + 1])
numbers = itertools.count(1)
running: dict[str, str] = {}
unanswered: list[dict] = []
asked: list[dict] = []
deaf: set[str] = set()
saving: set[str] = set()
designs: list[dict] = []
refusal: dict | None = None


def send(message: dict) -> None:
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def event(name: str, job: str | None, **fields: object) -> None:
    send({"event": name, "job": job, "data": fields})


def end(job: str) -> None:
    outputs = data / "outputs"
    outputs.mkdir(exist_ok=True)
    path = outputs / f"{job}.wav"
    path.write_bytes(b"RIFF")
    event(ENDS[running.pop(job)], job, path=str(path), format="wav", segments=[])


def make_book(ref: str | None) -> None:
    path = data / "books.json"
    books = json.loads(path.read_text()) if path.exists() else []
    if ref is None or ref not in books:
        path.write_text(json.dumps([*books, ref]))


def refused(params: dict) -> dict | None:
    if refusal:
        return refusal
    if params.get("text") == "bad":
        return {"code": "bad_request", "message": "Bad.", "detail": "the text"}
    if running or designs:
        return {"code": "busy", "message": "Busy.", "reason": "generation"}
    return None


def start(request: dict) -> None:
    params = request["params"]
    how = params.get("text")
    if how == "slow":  # each request is a task of its own: a later one can take the slot first
        threading.Timer(0.3, start, [{**request, "params": {**params, "text": "One."}}]).start()
        return
    if how == "die" or (how == "die once" and not (data / "died").exists()):
        (data / "died").touch()
        os._exit(3)
    if how == "hang":
        unanswered.append(request)
        return
    if how == "again" and running:
        send({"id": request["id"], "result": {"job": next(iter(running)), "existing": True}})
        return
    if error := refused(params):
        send({"id": request["id"], "error": error})
        return
    if how == "nothing":
        send({"id": request["id"], "result": {"job": None, "key": "cast1"}})
        return
    if request["method"] == "book.start":
        make_book(params.get("ref"))
    job = f"job-{next(numbers)}"
    running[job] = request["method"]
    if how == "deaf":
        deaf.add(job)
    if how == "saves":  # its result is being saved when the engine is told to end
        saving.add(job)
    if how in ("early", "short"):
        event("tts.chunk", job, index=0)
    if how == "short":
        end(job)
    send({"id": request["id"], "result": {"job": job, "id": "book-1"}})


def control(method: str, params: dict) -> object:
    global refusal
    if method == "test.refuse":
        refusal = params or None
    elif method == "test.end":
        for job in list(running):
            end(job)
        while designs:
            send({"id": designs.pop()["id"], "result": {"take": "t1", "path": str(data / "t1.wav")}})
    elif method == "voices.design_cancel":
        while designs:
            send({"id": designs.pop()["id"], "error": {"code": "cancelled", "message": "Cancelled."}})
    elif method == "test.crash":
        os._exit(3)
    elif method == "test.event":
        event(params["name"], params.get("job"))
    elif method == "test.answer":
        while unanswered:
            request = unanswered.pop()
            start({**request, "params": {**request["params"], "text": params.get("text")}})
    elif method == "test.asked":
        return {"asked": asked}
    elif method == "voices.list":
        return {"voices": [VOICE]}
    return {}


def main() -> None:
    event("ready", None, version="fake")
    for line in sys.stdin:
        request = json.loads(line)
        method, params = request["method"], request.setdefault("params", {})
        if not method.startswith("test."):
            asked.append({"method": method, "params": params})
        if method == "voices.design":
            if error := refused(params):
                send({"id": request["id"], "error": error})
            else:
                designs.append(request)
            continue
        if method in ENDS:
            start(request)
            continue
        send({"id": request["id"], "result": control(method, params)})
        if method == "shutdown":
            error = {"code": "cancelled", "message": "Cancelled.", "reason": "shutdown"}
            for job, kind in list(running.items()):
                if job in saving:
                    end(job)
                    continue
                event(f"{kind.split('.')[0]}.error", job, **error)
            for design in designs:
                send({"id": design["id"], "error": error})
            for request in unanswered:
                if request["method"] == "book.start":
                    make_book(request["params"].get("ref"))
            return
        if method.endswith("cancel"):
            for job in [job for job in running if params.get("job", job) == job and job not in deaf]:
                kind = running.pop(job).split(".", maxsplit=1)[0]
                event(f"{kind}.error", job, code="cancelled", message="Cancelled.")


main()
