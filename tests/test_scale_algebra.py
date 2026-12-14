"""Run the two existing function-style algebra checks under unittest, too."""

import unittest

import test_scale_constraints


class ScaleAlgebraTests(unittest.TestCase):
    def test_unary_compatibility(self):
        test_scale_constraints.test_unary_compatibility()

    def test_xor_algebra(self):
        test_scale_constraints.test_xor_algebra()
