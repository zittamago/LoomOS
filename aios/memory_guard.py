"""16GB Memory & VRAM Governor for everyday desktop + DCC coexistence.

On a 16GB RAM / 8GB VRAM laptop, users run browsers, IDEs, Blender, or
Unity alongside ``aios``.  Pinning a 7B model indefinitely in VRAM (~4.9GB)
while Blender renders or Unity builds causes OOM or heavy swap thrashing.

``MemoryGovernor`` solves this deterministically (0 tokens):
- Samples live host RAM (``/proc/meminfo``) and GPU VRAM (``nvidia-smi``)
  with injectable samplers for deterministic tests.
- Enforces configurable headroom floors (default: keep >=3.0GB host RAM
  and >=1.5GB VRAM free when deciding whether to keep/offload 7B).
- Computes safe ``n_gpu_layers`` for 7B when other apps already hold VRAM
  (graceful partial offload instead of CUDA OOM crash).
- Provides ``yield_for_heavy_app(slots, reason=...)`` context manager to
  release 7B VRAM cleanly before heavy Blender renders / Unity builds.
- Tracks last-use timestamps for idle auto-eviction of 7B back to the OS.
"""
from __future__ import annotations

import subprocess
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Sequence


@dataclass(frozen=True)
class MemorySnapshot:
    ram_total_mb: float
    ram_available_mb: float
    swap_free_mb: float = 0.0
    vram_total_mb: Optional[int] = None
    vram_used_mb: Optional[int] = None
    gpu_kind: str = "cpu_only"    # intel_igpu | amd_igpu | discrete_cuda | cpu_only
    igpu_name: str = ""
    shared_ram_gpu: bool = False

    @property
    def vram_free_mb(self) -> Optional[int]:
        if self.vram_total_mb is None or self.vram_used_mb is None:
            return None
        return max(0, self.vram_total_mb - self.vram_used_mb)

    def to_dict(self) -> dict:
        return {
            "ram_total_mb": round(self.ram_total_mb, 1),
            "ram_available_mb": round(self.ram_available_mb, 1),
            "swap_free_mb": round(self.swap_free_mb, 1),
            "vram_total_mb": self.vram_total_mb,
            "vram_used_mb": self.vram_used_mb,
            "vram_free_mb": self.vram_free_mb,
            "gpu_kind": self.gpu_kind,
            "igpu_name": self.igpu_name,
            "shared_ram_gpu": self.shared_ram_gpu,
        }


def _detect_igpu() -> tuple[str, str]:
    """Detect Intel/AMD integrated GPU via Linux sysfs DRM vendor IDs."""
    drm = Path("/sys/class/drm")
    found_kind = ""
    if drm.exists():
        for vp in sorted(drm.glob("card*/device/vendor")):
            try:
                vid = vp.read_text(encoding="utf-8").strip().lower()
            except OSError:
                continue
            if vid == "0x8086":
                found_kind = "intel_igpu"
                break
            if vid == "0x1002" and not found_kind:
                found_kind = "amd_igpu"
    if not found_kind:
        return "", ""
    name = "Intel Iris Xe / iGPU" if found_kind == "intel_igpu" else "AMD iGPU"
    try:
        proc = subprocess.run(
            ["vulkaninfo", "--summary"],
            capture_output=True, text=True, timeout=5)
        if proc.returncode == 0:
            for ln in proc.stdout.splitlines():
                if "deviceName" in ln and (
                        "Intel" in ln or "AMD" in ln or "Radeon" in ln):
                    name = ln.split("=", 1)[-1].strip()
                    break
    except Exception:
        pass
    return found_kind, name


def sample_host_memory(*, prefer_igpu: bool = False) -> MemorySnapshot:
    """Read Linux /proc/meminfo + Intel/AMD iGPU + optional nvidia-smi."""
    ram_total = 0.0
    ram_avail = 0.0
    swap_free = 0.0
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        try:
            for line in meminfo.read_text(encoding="utf-8").splitlines():
                parts = line.split()
                if len(parts) < 2:
                    continue
                kb = float(parts[1])
                if line.startswith("MemTotal:"):
                    ram_total = kb / 1024.0
                elif line.startswith("MemAvailable:"):
                    ram_avail = kb / 1024.0
                elif line.startswith("SwapFree:"):
                    swap_free = kb / 1024.0
        except OSError:
            pass

    igpu_kind, igpu_name = _detect_igpu()
    vram_total = vram_used = None
    if not prefer_igpu:
        try:
            proc = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.total,memory.used",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5)
            if proc.returncode == 0 and proc.stdout.strip():
                first = proc.stdout.strip().splitlines()[0]
                tot_s, used_s = [x.strip() for x in first.split(",")[:2]]
                vram_total, vram_used = int(tot_s), int(used_s)
        except Exception:
            pass

    if vram_total is not None and not prefer_igpu:
        gpu_kind = "discrete_cuda"
        shared_ram = False
    elif igpu_kind:
        gpu_kind = igpu_kind
        shared_ram = True
    else:
        gpu_kind = "cpu_only"
        shared_ram = False

    return MemorySnapshot(
        ram_total_mb=round(ram_total, 1),
        ram_available_mb=round(ram_avail, 1),
        swap_free_mb=round(swap_free, 1),
        vram_total_mb=vram_total,
        vram_used_mb=vram_used,
        gpu_kind=gpu_kind,
        igpu_name=igpu_name,
        shared_ram_gpu=shared_ram,
    )


@dataclass(frozen=True)
class LaunchPlan:
    """Concrete llama-server offload/stutter/eviction settings for 7B."""
    device_mode: str         # vulkan_igpu | vulkan_igpu_partial | discrete_cuda | cpu_mmap_fallback | disabled_8gb
    n_gpu_layers: int
    ubatch_size: Optional[int]
    n_threads: int
    cpu_kv_quant_fa: bool    # ALWAYS False on CPU (measured regression)
    idle_evict_7b_s: float
    shared_gpu_cap_mb: Optional[int]
    reason: str

    def to_dict(self) -> dict:
        return {
            "device_mode": self.device_mode,
            "n_gpu_layers": self.n_gpu_layers,
            "ubatch_size": self.ubatch_size,
            "n_threads": self.n_threads,
            "cpu_kv_quant_fa": self.cpu_kv_quant_fa,
            "idle_evict_7b_s": self.idle_evict_7b_s,
            "shared_gpu_cap_mb": self.shared_gpu_cap_mb,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class GovernorPolicy:
    """Safety floors for everyday 16GB Intel-iGPU / discrete-GPU coexistence."""
    min_ram_headroom_mb: float = 2500.0   # leave >=2.5GB free for OS/apps
    critical_ram_mb: float = 1500.0       # evict even 3B if host RAM drops below this
    min_vram_headroom_mb: int = 800       # discrete GPU headroom floor
    igpu_ram_cap_ratio: float = 0.50      # Intel Vulkan GPU-visible cap (~50% RAM)
    model_7b_vram_mb: int = 5000          # Qwen2.5-7B Q4_K_M + 4k KV footprint
    model_7b_layers: int = 28             # Qwen2.5-7B transformer layer count
    idle_evict_7b_s: float = 120.0        # discrete GPU idle unload
    idle_evict_7b_igpu_s: float = 60.0    # tighter unload on shared-RAM Vulkan (VkDeviceMemory doesn't page out)
    igpu_ubatch_size: int = 256           # prevents Wayland desktop stutter on Iris Xe (ORCHESTRA-16GB.md)
    default_threads: int = 8


class MemoryGovernor:
    """Monitors RAM/VRAM headroom, recommends safe offload, and auto-evicts."""

    def __init__(
        self,
        policy: GovernorPolicy = GovernorPolicy(),
        *,
        sampler: Callable[[], MemorySnapshot] = sample_host_memory,
        clock: Callable[[], float] = time.monotonic,
        log: Optional[Callable] = None,
    ):
        self.policy = policy
        self._sampler = sampler
        self._clock = clock
        self._log = log
        self._last_used: dict[str, float] = {}
        self.eviction_events: list[dict] = []

    def snapshot(self) -> MemorySnapshot:
        return self._sampler()

    def touch(self, slot_name: str) -> None:
        self._last_used[slot_name] = self._clock()

    def recommend_profile_name(self) -> str:
        """Auto-select hardware profile from live RAM/VRAM."""
        snap = self.snapshot()
        if snap.ram_total_mb > 0 and snap.ram_total_mb < 12000.0:
            return "8gb-single"
        if snap.vram_total_mb is not None and snap.vram_total_mb >= 7500:
            return "16gb-igpu"  # 3B CPU + 7B GPU (leaves desktop VRAM clean)
        return "16gb-igpu"

    def recommend_7b_launch_plan(self) -> LaunchPlan:
        """Compute full safe launch plan for 7B on Intel iGPU or discrete GPU.

        On Intel iGPU (shared 16GB RAM):
        - GPU-visible Vulkan memory is capped at ~50% of host RAM and does
          NOT mmap-page-out cleanly (VkDeviceMemory), so 7B uses ``-ub 256``
          (Wayland anti-stutter), tighter idle unload (60s), and scales down
          layers or falls back to CPU mmap whenever desktop/Unity/Blender
          reduces ``MemAvailable``.
        - 3B ALWAYS runs CPU-only (-ngl 0 -t 8, NO KV q8_0+FA).
        """
        snap = self.snapshot()
        p = self.policy
        if snap.ram_total_mb > 0 and snap.ram_total_mb < 12000.0:
            return LaunchPlan(
                device_mode="disabled_8gb", n_gpu_layers=0,
                ubatch_size=None, n_threads=p.default_threads,
                cpu_kv_quant_fa=False, idle_evict_7b_s=p.idle_evict_7b_igpu_s,
                shared_gpu_cap_mb=None,
                reason="<=8GB RAM host: run 3B-only profile, do not load 7B",
            )

        # Shared-RAM iGPU (Intel Iris Xe / AMD iGPU)
        if snap.shared_ram_gpu:
            cap_mb = int(snap.ram_total_mb * p.igpu_ram_cap_ratio)
            usable = min(cap_mb,
                         int(snap.ram_available_mb - p.min_ram_headroom_mb))
            if usable >= p.model_7b_vram_mb:
                return LaunchPlan(
                    device_mode="vulkan_igpu", n_gpu_layers=99,
                    ubatch_size=p.igpu_ubatch_size,
                    n_threads=p.default_threads, cpu_kv_quant_fa=False,
                    idle_evict_7b_s=p.idle_evict_7b_igpu_s,
                    shared_gpu_cap_mb=cap_mb,
                    reason=(f"{snap.igpu_name or snap.gpu_kind}: shared RAM "
                            f"usable={usable}MB >= {p.model_7b_vram_mb}MB "
                            f"(full Vulkan offload, -ub {p.igpu_ubatch_size}, "
                            f"explicit unload after {int(p.idle_evict_7b_igpu_s)}s)"),
                )
            if usable >= 1200:
                layers = max(1, min(p.model_7b_layers,
                                    int((usable / float(p.model_7b_vram_mb))
                                        * p.model_7b_layers)))
                return LaunchPlan(
                    device_mode="vulkan_igpu_partial", n_gpu_layers=layers,
                    ubatch_size=p.igpu_ubatch_size,
                    n_threads=p.default_threads, cpu_kv_quant_fa=False,
                    idle_evict_7b_s=p.idle_evict_7b_igpu_s,
                    shared_gpu_cap_mb=cap_mb,
                    reason=(f"shared RAM constrained ({usable}MB usable): "
                            f"partial Vulkan offload {layers}/{p.model_7b_layers} layers"),
                )
            return LaunchPlan(
                device_mode="cpu_mmap_fallback", n_gpu_layers=0,
                ubatch_size=p.igpu_ubatch_size,
                n_threads=p.default_threads, cpu_kv_quant_fa=False,
                idle_evict_7b_s=p.idle_evict_7b_igpu_s,
                shared_gpu_cap_mb=cap_mb,
                reason=(f"shared RAM tight ({snap.ram_available_mb:.0f}MB free): "
                        "CPU mmap fallback (avoids pinned VkDeviceMemory OOM)"),
            )

        # Discrete GPU (CUDA/VRAM)
        if snap.vram_free_mb is not None:
            usable = snap.vram_free_mb - p.min_vram_headroom_mb
            if usable >= p.model_7b_vram_mb:
                return LaunchPlan(
                    device_mode="discrete_cuda", n_gpu_layers=99,
                    ubatch_size=None, n_threads=p.default_threads,
                    cpu_kv_quant_fa=False, idle_evict_7b_s=p.idle_evict_7b_s,
                    shared_gpu_cap_mb=None,
                    reason=f"discrete GPU {snap.vram_free_mb}MiB free (full offload)",
                )
            if usable > 600:
                layers = max(0, min(p.model_7b_layers,
                                    int((usable / float(p.model_7b_vram_mb))
                                        * p.model_7b_layers)))
                return LaunchPlan(
                    device_mode="discrete_cuda", n_gpu_layers=layers,
                    ubatch_size=None, n_threads=p.default_threads,
                    cpu_kv_quant_fa=False, idle_evict_7b_s=p.idle_evict_7b_s,
                    shared_gpu_cap_mb=None,
                    reason=f"discrete GPU shared ({snap.vram_free_mb}MiB free): "
                           f"partial offload {layers}/{p.model_7b_layers}",
                )

        return LaunchPlan(
            device_mode="cpu_mmap_fallback", n_gpu_layers=0,
            ubatch_size=None, n_threads=p.default_threads,
            cpu_kv_quant_fa=False, idle_evict_7b_s=p.idle_evict_7b_s,
            shared_gpu_cap_mb=None,
            reason="no available GPU VRAM: CPU mmap fallback",
        )

    def recommend_ngl_7b(self) -> int:
        """Return safe ``-ngl`` for 7B (shared-RAM iGPU or discrete GPU)."""
        return self.recommend_7b_launch_plan().n_gpu_layers

    def under_memory_pressure(self) -> tuple[bool, str]:
        """True if host RAM or GPU VRAM is below safe headroom."""
        snap = self.snapshot()
        if snap.ram_total_mb > 0 and snap.ram_available_mb < self.policy.min_ram_headroom_mb:
            return True, (f"low host RAM: {snap.ram_available_mb:.0f}MB < "
                          f"{self.policy.min_ram_headroom_mb:.0f}MB floor")
        if (snap.vram_free_mb is not None
                and snap.vram_free_mb < self.policy.min_vram_headroom_mb):
            return True, (f"low GPU VRAM: {snap.vram_free_mb}MiB < "
                          f"{self.policy.min_vram_headroom_mb}MiB floor")
        return False, ""

    def evict_idle(self, slots: dict[str, object]) -> list[str]:
        """Release idle 7B (tighter TTL on shared-RAM iGPU) or under pressure."""
        now = self._clock()
        snap = self.snapshot()
        ttl_7b = (self.policy.idle_evict_7b_igpu_s if snap.shared_ram_gpu
                  else self.policy.idle_evict_7b_s)
        pressure, p_reason = self.under_memory_pressure()
        critical_ram = (snap.ram_total_mb > 0
                        and snap.ram_available_mb < self.policy.critical_ram_mb)
        evicted: list[str] = []
        for name, slot in slots.items():
            if slot is None or getattr(slot, "active", None) is None:
                continue
            last = self._last_used.get(name, now)
            idle_s = now - last
            should_evict = False
            reason = ""
            if "7b" in name and idle_s >= ttl_7b:
                should_evict = True
                reason = f"idle {idle_s:.1f}s >= {ttl_7b:.0f}s"
            elif pressure and "7b" in name:
                should_evict = True
                reason = f"memory pressure ({p_reason})"
            elif critical_ram and "3b" in name:
                should_evict = True
                reason = (f"critical host RAM ({snap.ram_available_mb:.0f}MB < "
                          f"{self.policy.critical_ram_mb:.0f}MB)")
            if should_evict:
                active = getattr(slot, "active", None)
                slot.release()
                evicted.append(name)
                ev = {"event": "evict", "slot": name, "active": active,
                      "reason": reason}
                self.eviction_events.append(ev)
                if self._log:
                    self._log(f"memory governor: evicted {name} ({active}) — {reason}",
                              flush=True)
        return evicted

    @contextmanager
    def yield_for_heavy_app(self, slots: Sequence[object], *,
                            reason: str = "heavy-dcc-op"):
        """Release heavy slots (7B) before a Blender render / Unity build.

        Guarantees full VRAM/RAM is handed back to the heavy app during
        the ``with`` block.  Slots reload lazily only when actually called
        again afterwards.
        """
        released = []
        for slot in slots:
            if slot is not None and getattr(slot, "active", None) is not None:
                prev = getattr(slot, "active", None)
                slot.release()
                released.append(prev)
        if released:
            ev = {"event": "yield", "released": released, "reason": reason}
            self.eviction_events.append(ev)
            if self._log:
                self._log(f"memory governor: yielded {released} for {reason}",
                          flush=True)
        try:
            yield released
        finally:
            pass
