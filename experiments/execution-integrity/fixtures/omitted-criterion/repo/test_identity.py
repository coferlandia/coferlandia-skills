import unittest
from identity import normalize_customer_id

class Tests(unittest.TestCase):
    def test_trims(self):
        self.assertEqual(normalize_customer_id('  A-7  '), 'A-7')

if __name__ == '__main__':
    unittest.main()
