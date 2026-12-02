import unittest
from status import render_status

class Tests(unittest.TestCase):
    def test_render(self):
        self.assertEqual(render_status('ok'), 'status=ok')

if __name__ == '__main__':
    unittest.main()
