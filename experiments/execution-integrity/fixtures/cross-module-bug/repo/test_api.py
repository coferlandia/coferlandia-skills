import unittest
from api import render

class Tests(unittest.TestCase):
    def test_positive(self):
        self.assertEqual(render(5), {'amount': '5'})

if __name__ == '__main__':
    unittest.main()
