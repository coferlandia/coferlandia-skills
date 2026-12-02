import unittest
from ages import parse_age

class Tests(unittest.TestCase):
    def test_decimal(self):
        self.assertEqual(parse_age('42'), 42)

if __name__ == '__main__':
    unittest.main()
