# Worker frames

The window owns the model name, base revision, vector width, learning rate, norm budget, and worker allocations. An allocation identifies a worker, ticket revision, binary scale exponent, and count of frame ordinals beginning at zero.

A packet contains those worker ticket fields, its `ordinal`, physical `slots`, `words` and `valid`. `words` contains little-endian signed 32-bit values in row order. `valid` is a low-bit-first validity bitmap. A row appears in the gradient mass only when its bit is set. The scale exponent is applied to the wire words by dividing by the power of two indicated by `scale`. The preview represents exact masses as `[numerator, denominator]` pairs. Its `clip` section shows the float coordinates computed for an optimizer update and the applied factor.

An all-masked capture can prove that its allocation arrived. A preview without effective tokens has no numerical update. Arrival evidence binds a window allocation to the decoded rows independent of physical padding contents.
