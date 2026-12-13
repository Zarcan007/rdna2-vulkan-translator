import unittest

from rdna2vulkan.translator import TranslationError, translate


class TranslateTests(unittest.TestCase):
    def test_float_alu_and_disassembly_address(self):
        result = translate(
            "0000000000000000: 7E0002FF v_mov_b32_e32 v0, 0x3f800000\n"
            "0000000000000004: 06020100 v_add_f32_e32 v1, v0, v0\n"
            "0000000000000008: BF810000 s_endpgm\n"
        )
        self.assertIn("uint v0 = 0u;", result.source)
        self.assertIn(
            "floatBitsToUint((uintBitsToFloat(v0) + uintBitsToFloat(v0)))",
            result.source,
        )
        self.assertEqual(result.instruction_count, 2)

    def test_integer_and_reverse_shift(self):
        result = translate("v_mov_b32 v0, 0xff\nv_lshlrev_b32 v1, 2, v0\n")
        self.assertIn("(v0 << (0x00000002u & 31u))", result.source)

    def test_move_immediates_preserve_integer_bits_and_float_literal(self):
        result = translate("v_mov_b32 v0, 1\nv_mov_b32 v1, 1.0")
        self.assertIn("v0 = 0x00000001u;", result.source)
        self.assertIn("v1 = floatBitsToUint(1.0);", result.source)

    def test_stage_specific_glsl(self):
        vertex = translate("v_mov_b32 v0, 1", "vertex")
        fragment = translate("v_mov_b32 v0, 1", "fragment")
        self.assertIn("gl_Position", vertex.source)
        self.assertIn("fragment output interface", fragment.source)
        self.assertNotIn("local_size_x", vertex.source)

    def test_unknown_instruction_fails_with_line(self):
        with self.assertRaisesRegex(TranslationError, "line 2: unsupported instruction 'v_load'"):
            translate("s_nop 0\nv_load v0, v1, s[0:1], 0")

    def test_bad_operand_count_and_empty_input_fail(self):
        with self.assertRaisesRegex(TranslationError, "expects 3 operands, got 2"):
            translate("v_add_f32 v0, v1")
        with self.assertRaisesRegex(TranslationError, "no supported instructions"):
            translate("s_endpgm")

    def test_invalid_stage_fails(self):
        with self.assertRaisesRegex(TranslationError, "unsupported shader stage"):
            translate("v_mov_b32 v0, 1", "geometry")

    def test_scalar_instruction_rejects_vector_source(self):
        with self.assertRaisesRegex(TranslationError, "expected s register for source"):
            translate("s_mov_b32 s0, v1")


if __name__ == "__main__":
    unittest.main()
