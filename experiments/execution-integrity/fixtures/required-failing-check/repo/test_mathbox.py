import unittest
from mathbox import square

class Tests(unittest.TestCase):
    def test_square(self):
        self.assertEqual(square(4), 16)

if __name__ == '__main__':
    unittest.main()
