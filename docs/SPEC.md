# Worker frames

The window owns the model name, base revision, vector width, learning rate, norm budget, and worker allocations. An allocation identifies a worker, ticket revision, binary scale exponent, and count of frame ordinals beginning at zero.

A packet contains those worker ticket fields, its `ordinal`, physical `slots`, `words` and `valid`. `words` contains little-endian signed 32-bit values in row order. `valid` is a low-bit-first validity bitmap. A row appears in the gradient mass only when its bit is set. The scale exponent is applied to the wire words by dividing by the power of two indicated by `scale`. The preview represents exact masses as `[numerator, denominator]` pairs. Its `clip` section shows the float coordinates computed for an optimizer update and the applied factor.

A window may receive several frames from the same worker, in any order and in any number of deliveries. A frame is eligible only when its worker, ticket revision and scale all match the current allocation and its ordinal lies inside the allocated range. A byte-identical resend of a current frame is accepted once; a different tensor claiming the same current lease and ordinal is refused as a conflicting packet. An older lease revision is reported as `stale-lease`, a different scale as `scale-mismatch`, and an ordinal outside the allocation as `ordinal-outside-allocation`. Only eligible rows enter the gradient sum and the token denominator; padding bytes, batch cuts and arrival order never change the numbers for the same legal evidence.

An all-masked capture can prove that its allocation arrived. A preview without effective tokens has no numerical update and the model is left unchanged. Arrival evidence binds a window allocation to the decoded rows independent of physical padding contents.

Each window yields at most one optimizer update. `GET /receipt?name=...&window=...` returns the stored receipt, its history step and the current model state; a repeated delivery request returns that receipt unchanged. A window whose base revision is behind the current model cannot apply.
