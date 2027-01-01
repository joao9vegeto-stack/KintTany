# Wrong battle portraits: x87 precision, not textures

The engine turns a portrait index into an animation frame: it stores
`n * fps`, later evaluates `stored / fps - 1`, truncates to 16.16 and advances
one frame. `fps` is `(1/60) * 60`.

- In double that product is 1.00000005, so some frames truncate to `n - 1`:
  2, 4, 8, 9, 16, 17, 32, 33, 64, 65.
- In single it is exactly 1, and every frame is right.

Direct3D 9 selects single precision at `CreateDevice` unless the game passes
`D3DCREATE_FPU_PRESERVE`. This game does not pass it. The host kit left the
precision unchanged, so frames 2 and 17 showed the previous fighter while
names 1 and 5 stayed correct, exactly as observed.

The repair selects single precision at `CreateDevice`, and re-lifts the
functions that use the frame clock or truncate x87 values so that they honour
the control word. Other x87 code stays in double.
`SSSS_X87_CONTROL_ENTRY 00541530 pc=0` in the log shows the repaired sprite
evaluation running in single precision.
