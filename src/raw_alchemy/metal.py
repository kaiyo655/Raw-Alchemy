"""Optional macOS compute backend. Never mutate the CPU input on failure."""
import logging
import os
import sys
import threading

import numpy as np

_SOURCE = """
#include <metal_stdlib>
using namespace metal;

float3 pixel(device const ushort *src, uint x, uint y, uint width) {
    uint i = 3 * (y * width + x);
    return float3(src[i], src[i+1], src[i+2]) / 65535.0f;
}

kernel void load_rgb(device const ushort *src [[buffer(0)]],
                     device packed_float3 *dst [[buffer(1)]],
                     constant uint *p [[buffer(2)]],
                     uint i [[thread_position_in_grid]]) {
    uint w=p[0], h=p[1], ow=p[2], oh=p[3];
    if (i >= ow*oh) return;
    if (w == ow && h == oh) {
        dst[i] = pixel(src, i%w, i/w, w);
        return;
    }
    // Match scipy.ndimage.zoom(order=1, grid_mode=False).
    float2 pos = float2(i%ow, i/ow) * float2(w-1,h-1)
                 / float2(max(ow-1,1u),max(oh-1,1u));
    uint2 a = min(uint2(pos), uint2(w-1,h-1));
    uint2 b = min(a+1u, uint2(w-1,h-1));
    float2 f = fract(pos);
    dst[i] = mix(mix(pixel(src,a.x,a.y,w), pixel(src,b.x,a.y,w), f.x),
                 mix(pixel(src,a.x,b.y,w), pixel(src,b.x,b.y,w), f.x), f.y);
}

kernel void develop(device const packed_float3 *src [[buffer(0)]],
                    device packed_float3 *dst [[buffer(1)]],
                    constant packed_float3 *p [[buffer(2)]],
                    constant uint &count [[buffer(3)]],
                    uint i [[thread_position_in_grid]]) {
    if (i >= count) return;
    float3 v = src[i];
    float l = dot(v,float3(p[0]));
    v = max((l + (v-l)*1.25f - 0.18f)*1.1f + 0.18f, 0.0f);
    dst[i] = max(float3(dot(v,float3(p[1])), dot(v,float3(p[2])),
                        dot(v,float3(p[3]))), 1e-6f);
}

kernel void display_rgb(device const float *src [[buffer(0)]],
                        device float *dst [[buffer(1)]],
                        constant uint &count [[buffer(2)]],
                        uint i [[thread_position_in_grid]]) {
    if (i >= count) return;
    float v = saturate(src[i]);
    float l = v < 0.081f ? v/4.5f : pow((v+0.099f)/1.099f, 1.0f/0.45f);
    dst[i] = l <= 0.0031308f ? l*12.92f : 1.055f*pow(l,1.0f/2.4f)-0.055f;
}
"""

_lock = threading.Lock()
_backend = None
_supported = sys.platform == "darwin" and os.getenv("RAW_ALCHEMY_METAL") != "0"
_disabled = not _supported


def device_status():
    """Probe availability without compiling shaders or claiming an active render."""
    if sys.platform != "darwin":
        return "Metal requires macOS"
    if os.getenv("RAW_ALCHEMY_METAL") == "0":
        return "Metal disabled by RAW_ALCHEMY_METAL=0"
    try:
        import Metal
        device = Metal.MTLCreateSystemDefaultDevice()
        if device is not None:
            return str(device.name())
    except Exception:
        logging.getLogger(__name__).debug("Metal device probe failed", exc_info=True)
    return "No Metal device available"


class RenderSession:
    """Track the actual backend for one render, independently of concurrent jobs."""

    def __init__(self, mode="Auto"):
        self.mode = mode
        self.used_gpu = False
        self.used_cpu = False
        self.fallback = False

    def compute(self, name, src, shape, params=None):
        # Auto avoids queueing behind a simultaneous render. Explicit Metal waits.
        if self.mode == "CPU" or (self.mode == "Auto" and _lock.locked()):
            self.used_cpu = True
            return None
        result = compute(name, src, shape, params)
        if result is None:
            self.used_cpu = True
            self.fallback = self.mode == "Metal GPU" or _supported
        else:
            self.used_gpu = True
        return result

    @property
    def status(self):
        if self.used_gpu:
            return "Metal + CPU" if self.used_cpu else "Metal"
        if self.used_cpu:
            return "CPU (fallback)" if self.fallback else "CPU"
        return "Idle"


class _Backend:
    def __init__(self, metal):
        self.device = metal.MTLCreateSystemDefaultDevice()
        if self.device is None:
            raise RuntimeError("No Metal device")
        self.queue = self.device.newCommandQueue()
        self.library, error = self.device.newLibraryWithSource_options_error_(_SOURCE, None, None)
        if self.library is None:
            raise RuntimeError(str(error))
        self.pipelines = {}

    def run(self, name, src, shape, params):
        if name not in self.pipelines:
            function = self.library.newFunctionWithName_(name)
            pipeline, error = self.device.newComputePipelineStateWithFunction_error_(function, None)
            if pipeline is None:
                raise RuntimeError(str(error))
            self.pipelines[name] = pipeline
        pipeline = self.pipelines[name]
        out = np.empty(shape, dtype=np.float32)
        count = out.size if name == "display_rgb" else out.size // 3
        limit = None if name == "load_rgb" else np.array([count], np.uint32)
        buffers = []
        for array in (src, out, params, limit):
            if array is None:
                continue
            buffer = self.device.newBufferWithLength_options_(array.nbytes, 0)
            if buffer is None:
                raise MemoryError("Metal shared buffer allocation failed")
            if array is not out:
                shared = np.frombuffer(buffer.contents().as_buffer(array.nbytes), dtype=array.dtype)
                shared[:] = array.reshape(-1)
            buffers.append(buffer)

        command = self.queue.commandBuffer()
        encoder = command.computeCommandEncoder()
        encoder.setComputePipelineState_(pipeline)
        for index, buffer in enumerate(buffers):
            encoder.setBuffer_offset_atIndex_(buffer, 0, index)
        width = min(256, pipeline.maxTotalThreadsPerThreadgroup())
        groups = (count + width - 1) // width
        encoder.dispatchThreadgroups_threadsPerThreadgroup_((groups, 1, 1), (width, 1, 1))
        encoder.endEncoding()
        command.commit()
        command.waitUntilCompleted()
        if command.status() != 4:  # MTLCommandBufferStatusCompleted
            raise RuntimeError(str(command.error()))
        out.view(np.uint8).reshape(-1)[:] = np.frombuffer(
            buffers[1].contents().as_buffer(out.nbytes), dtype=np.uint8)
        return out


def compute(name, src, shape, params=None):
    global _backend, _disabled
    dtype = np.uint16 if name == "load_rgb" else np.float32
    if (_disabled or src.dtype != dtype or src.ndim != 3 or src.shape[2] != 3
            or not src.flags.c_contiguous or not src.size or not all(shape)):
        return None
    with _lock:
        if _disabled:
            return None
        try:
            import Metal
            import objc
            with objc.autorelease_pool():
                if _backend is None:
                    _backend = _Backend(Metal)
                return _backend.run(name, src, shape, params)
        except Exception:
            _disabled = True
            logging.getLogger(__name__).warning("Metal unavailable, using CPU", exc_info=True)
            return None


def load_linear(raw, max_dim=None, *, session=None):
    h, w = raw.shape[:2]
    scale = min(1., max_dim / max(h, w)) if max_dim else 1.
    oh, ow = round(h * scale), round(w * scale)
    params = np.array([w, h, ow, oh], np.uint32)
    result = (session or RenderSession()).compute("load_rgb", raw, (oh, ow, 3), params)
    if result is not None:
        return result
    img = raw.astype(np.float32) / 65535.0
    if scale < 1:
        from scipy.ndimage import zoom
        img = zoom(img, (scale, scale, 1), order=1)
    return img
