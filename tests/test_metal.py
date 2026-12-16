import sys
import unittest
from unittest.mock import patch

import numpy as np
from scipy.ndimage import zoom

from raw_alchemy import metal, utils


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.raw = np.random.default_rng(12).integers(65536, size=(37, 53, 3), dtype=np.uint16)

    def check_render(self):
        import colour
        cs = colour.RGB_COLOURSPACES['ProPhoto RGB']
        matrix = colour.matrix_RGB_to_RGB(cs, colour.RGB_COLOURSPACES['sRGB'])
        linear = self.raw.astype(np.float32) / 65535
        np.testing.assert_allclose(metal.load_linear(self.raw), linear, atol=2e-7)
        scale = 31 / 53
        expected = zoom(linear, (scale, scale, 1), order=1)
        np.testing.assert_allclose(metal.load_linear(self.raw, 31), expected, atol=1e-5)

        ref = utils.apply_saturation_and_contrast(linear.copy(), colourspace=cs)
        utils.apply_matrix_inplace(ref, matrix)
        np.testing.assert_allclose(utils.develop_linear(linear.copy(), cs, matrix),
                                   np.maximum(ref, 1e-6), atol=2e-6)
        clipped = np.clip(ref, 0, 1)
        utils.bt709_to_srgb_inplace(clipped)
        np.testing.assert_allclose(utils.preview_rgb(ref), clipped, atol=2e-6)

    @patch.object(metal, '_disabled', True)
    def test_cpu(self):
        self.check_render()

    @unittest.skipUnless(sys.platform == 'darwin', 'Requires a Mac with Metal')
    @patch.object(metal, '_disabled', False)
    def test_gpu(self):
        import Metal
        if Metal.MTLCreateSystemDefaultDevice() is None:
            self.skipTest("No Metal device on this Mac")
        self.check_render()
        self.assertFalse(metal._disabled)
        self.assertTrue({'load_rgb', 'develop', 'display_rgb'} <= metal._backend.pipelines.keys())

    def test_failure_retries_on_cpu(self):
        before = self.raw.copy()
        with patch.object(metal, '_disabled', False), patch.dict(sys.modules, {'Metal': None}):
            with self.assertLogs(metal.__name__, level='WARNING'):
                result = metal.load_linear(self.raw)
            self.assertTrue(metal._disabled)
        np.testing.assert_array_equal(before, self.raw)
        np.testing.assert_array_equal(result, before.astype(np.float32) / 65535)
