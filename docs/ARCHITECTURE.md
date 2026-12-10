# Control surface

- `POST /models` initializes a named dense head with its starting weights and optional momentum.
- `POST /windows` registers the training allocation. `GET /windows?name=...` lists known allocations; `GET /window?window=...` reads one allocation with its closing state.
- `POST /preview` computes coverage and the clipped gradient from a request with `window` and `packets`.
- `POST /apply` processes a complete preview and advances the named model. The optional `delivery` string identifies the request; repeating it returns the original receipt.
- `POST /close` explicitly closes a window and delivers its complete belts (see below).
- `POST /resume` feeds a legal correction to a window that was closed while a belt was still short.
- `GET /models?name=...` shows current weights; `&pending=1` also lists windows that have not delivered, flagged `stale` when their base is behind the model.
- `GET /history?name=...` shows committed steps in reverse order; `&pending=1` wraps them as `steps` together with the `pending_windows`.
- `GET /receipt?name=...&window=...` reads back the delivery receipt, the matching history step and the current model state.
- `POST /score` takes `model` and `features`, scores the rows using the current weights, and returns their model revision.
- `POST /diagnostics` takes the preview request layout and shows each worker's numerical contribution.

## Closing a window

`POST /close` takes `{"window": "belt-42", "packets": [...], "behaviour": "submit-complete"}`
(or a capture whose `window` is the registration document). The chosen product
behaviour is `submit-complete`:

- every belt whose allocated ordinals are all present is submitted, even when
  another belt is still waiting for a correction;
- frames belonging to a belt that is itself short are left out of both the
  gradient sum and the token denominator;
- the window settles for good: at most one update per window, and a later legal
  correction is recorded (`status: late-correction`) without touching weights,
  momentum or revision.

`hold-incomplete` is the alternative, selectable per request or with
`BELTSTEP_CLOSE_BEHAVIOUR`: an incomplete close leaves the window open and the
model unchanged, and a later legal correction can complete the same window. A
plain close with every belt present behaves identically under both.

Both behaviours return `state` (`open`, `closed`, `filled`), `status`,
`behaviour`, `belts.used`, `belts.waiting`, `coverage`, `evidence`, `tokens` and,
when the model moved, the `receipt`.

Packet parsing consumes JSON and produces decoded coordinates. The allocation
book has its own table and reads immutable windows from the database. The draft
service matches the two and passes eligible packets to the accumulator and
clipper. The optimizer accepts the resulting draft and stores the update, its
history step and its delivery receipt in one SQLite transaction. Training
diagnostics use an in-memory allocation book when running simulations.
