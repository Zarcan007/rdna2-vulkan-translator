# RDNA 2 Vulkan Shader Workbench

A Python/Tkinter desktop prototype that batch-processes AMD RDNA 2 `.s` and
`.asm` disassembly files from a selected folder. It emits Vulkan GLSL 450
scaffolds and can compile those files to SPIR-V with `glslangValidator`.

## Run

Requires Python 3.10+ and Tkinter (often packaged separately on Linux).

```bash
python -m rdna2vulkan
```

Choose an input folder, output folder, and shader stage. The optional SPIR-V
step runs only when `glslangValidator` is on `PATH`; generated GLSL and a
`_translation_report.txt` are saved even when compilation is unavailable.

Run the translator tests with:

```bash
python -m unittest discover -s tests -v
```

Tagged pushes matching `v*` trigger Windows and Linux builds. The workflow
publishes `RDNA2Vulkan.exe` and an amd64 `.deb` as assets on the matching
GitHub Release. The Debian package targets amd64 systems with glibc 2.35 or
newer. Linux builds require `dpkg-deb`; local package builds can use
`sh packaging/build_deb.sh VERSION EXECUTABLE OUTPUT_DIRECTORY`.

## Current translation subset

Supported instructions: `v_mov_b32`, `s_mov_b32`, `v_add_f32`,
`v_sub_f32`, `v_mul_f32`, `v_min_f32`, `v_max_f32`, `v_fma_f32`,
`v_add_u32`, `v_sub_u32`, `v_mul_lo_u32`, `v_and_b32`, `v_or_b32`,
`v_xor_b32`, `v_lshlrev_b32`,
`v_lshrrev_b32`, `v_cvt_f32_u32`, and `v_cvt_u32_f32`.
`s_endpgm`, `s_nop`, and `v_nop` are ignored. Unknown instructions,
operand modifiers, and malformed lines stop translation for that file with a
line-numbered error; they are not silently approximated.

## Important limitations

This is an iterative prototype, **not** a complete or generally
semantics-preserving RDNA 2 decompiler. Plain disassembly does not provide
enough information to reconstruct the original Vulkan descriptor layouts,
shader-stage interfaces, workgroup configuration, or application ABI.
Consequently, this version:

- initializes all referenced SGPR/VGPR values to zero;
- uses a one-thread workgroup for compute and default stage entry points;
- does not implement branches, memory operations, barriers, packed data,
  predicates, instruction modifiers, or most RDNA 2 ISA instructions;
- does not preserve original shader I/O or resource behavior.

The output is useful for developing and inspecting the supported ALU subset,
but must not be treated as an equivalent replacement shader. Always inspect
the generated source and report, and validate the result for the target
application and GPU.
