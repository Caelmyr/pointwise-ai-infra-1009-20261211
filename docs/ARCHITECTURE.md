# Control surface

- `POST /models` initializes a named dense head with its starting weights and optional momentum.
- `POST /windows` registers the training allocation. `GET /windows?name=...` lists known allocations.
- `POST /preview` computes coverage and the clipped gradient from a request with `window` and `packets`.
- `POST /apply` processes a complete preview and advances the named model.
- `GET /models?name=...` shows current weights. `GET /history?name=...` shows committed steps in reverse order.
- `POST /score` takes `model` and `features`, scores the rows using the current weights, and returns their model revision.
- `POST /diagnostics` takes the preview request layout and shows each worker's numerical contribution.

Use `GET /routes` for the full route inventory. The service listens locally by default. Run `sweep` before and after changing the packet processing path to compare processing cost at two input sizes.

Packet parsing consumes JSON and produces decoded coordinates. The allocation book has its own table and reads immutable windows from the database. The draft service matches the two and passes eligible packets to the accumulator and clipper. The optimizer accepts the resulting draft and stores the update in one SQLite transaction. Training diagnostics use an in-memory allocation book when running simulations.
