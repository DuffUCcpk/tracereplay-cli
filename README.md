# tracereplay-cli

Replays failed HTTP traces recorded in JSONL and stores each attempt in SQLite.

```
python -m tracereplay.cli failures.jsonl --max-retries 2
```
