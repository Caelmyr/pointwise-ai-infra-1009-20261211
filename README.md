# Beltstep

Beltstep traces distributed training gradients for a conveyor defect classifier and applies complete windows to a SQLite-backed momentum head.

## Run locally with Python 3.11

```bash
export PYTHONPATH=src
python3 -m unittest discover -s tests -v
python3 -m beltstep --db /tmp/beltstep.sqlite3 demo
python3 -m beltstep bench --size 1600 --passes 5
python3 -m beltstep fuzz --size 241 --passes 16
```

## Inspect an individual window

```bash
python3 -m beltstep --db /tmp/beltstep-lab.sqlite3 request POST /models fixtures/defect-head.json
python3 -m beltstep --db /tmp/beltstep-lab.sqlite3 request POST /windows fixtures/belt-42.json
python3 -m beltstep --db /tmp/beltstep-lab.sqlite3 request POST /preview fixtures/complete-packets.json
python3 -m beltstep --db /tmp/beltstep-lab.sqlite3 request POST /close fixtures/complete-packets.json
python3 -m beltstep --db /tmp/beltstep-lab.sqlite3 request GET '/receipt?name=defect-head&window=belt-42'
python3 -m beltstep --db /tmp/beltstep-lab.sqlite3 request GET '/history?name=defect-head'
python3 -m beltstep --db /tmp/beltstep-lab.sqlite3 request GET '/models?name=defect-head&pending=1'
```

`POST /close` settles a window explicitly (see [operations](docs/ARCHITECTURE.md)).
The field capture `fixtures/field-capture.json` closes the same window with one
stale lease and only the two eastern tokens eligible:

```bash
python3 -m beltstep --db /tmp/beltstep-field.sqlite3 request POST /models fixtures/defect-head.json
python3 -m beltstep --db /tmp/beltstep-field.sqlite3 request POST /windows fixtures/belt-42.json
python3 -m beltstep --db /tmp/beltstep-field.sqlite3 request POST /close fixtures/field-capture.json
python3 -m beltstep --db /tmp/beltstep-field.sqlite3 request POST /resume fixtures/complete-packets.json
```

`request` and `serve` use the same application. `inspect --revision 3` compares two field captures. The other read operations include rank mass diagnostics, model scoring and recent allocations. See [wire format](docs/SPEC.md) and [operations](docs/ARCHITECTURE.md).

## Optional container

```bash
docker compose up --build
```
