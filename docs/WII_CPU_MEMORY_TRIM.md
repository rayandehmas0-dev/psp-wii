# Wii runtime CPU and memory trim

## Changes in this branch

- PerfSnapshot sampling now runs only when the performance overlay is enabled. CPU,
  GE-submission, and presentation timer reads are skipped when both the overlay
  and file logging are disabled, including the per-primitive SoftGPU call site.
  The default profile has the overlay disabled, so the half-second FPS/SPEED/
  heap sampling work is skipped during normal play.
- The two-second PerfMemory check remains active. It still records the latest
  heap snapshot and releases the software vertex cache and idle GX readback
  scratch if the heap crosses the existing pressure threshold.
- The performance profile continues to disable logging, the overlay, CPU
  profiling, and diagnostic trace by default.
- The Broadway emitter uses a fixed 928-byte stack staging buffer during
  compilation and performs no heap allocation. The runtime code cache is a
  fixed 59,392-byte (58 KiB) executable buffer plus bounded metadata; it never grows.
- Ordinary aligned PSP byte/halfword/word loads and stores now consult the
  existing 1 MiB Wii page table directly, avoiding a duplicate span check on
  every mapped access. Unaligned merges use an aligned base; partial pages,
  scratchpad, unmapped addresses, MMIO, and alignment faults retain the
  existing bounded fallback/handler path. WII_REFERENCE_ADDRESS_TRANSLATION
  still disables the direct page-table fast path.
- CI runs the load/store differential test against the original handler and a
  focused integration guard for the page-table/reference-mode switch.
- JIT cache misses no longer zero-fill the full guest-word/output arrays before
  writing them: only initialized instruction and emitted-code ranges are read.
  The emitter's private staging arrays follow the same write-before-read rule.

## Memory intentionally retained

The following are not redundant allocations and must not be removed:

- 32 MiB PSP guest RAM: required for PSP 1K guest address-space semantics.
- 2 MiB PSP guest VRAM: required for guest graphics memory and GE texture/
  framebuffer behavior.
- PSP scratchpad and optional compatibility null page: required by guest
  address mappings and compatibility flags.
- The 1 MiB address-translation page table: 1024 host pointers used to avoid
  repeated memory-map translation; 4 KiB on the 32-bit Wii.
- GX texture cache and CPU sprite cache: avoid repeated texture conversion or
  CPU drawing work.
- The reusable display-source memo and 256 KiB GX FIFO in normal-memory mode:
  the low-memory profile shrinks these but can increase CPU work and upload
  stalls. Do not enable low-memory mode without measurements.

## What is not claimed

This trim does not promise a measured frame-rate increase. The skipped
half-second sampling is bookkeeping overhead, not the main PSP CPU bottleneck.
The dominant CPU limitation remains incomplete JIT coverage: eligible
straight-line integer blocks execute through Broadway, while memory, branches,
VFPU, traps, and unsupported instructions still use the interpreter. The
memory page fast path reduces address-translation work but is not a substitute
for expanding the JIT with precise exception and delay-slot semantics.
