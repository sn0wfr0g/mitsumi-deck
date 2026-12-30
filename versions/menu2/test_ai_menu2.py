import importlib.util, unittest
spec=importlib.util.spec_from_loader("m2",loader=None)
src=open("ai-menu2").read().replace('if __name__ == "__main__":','if False:')
mod=type(sys:=__import__("sys"))("m2"); exec(compile(src,"ai-menu2","exec"),mod.__dict__)
class T(unittest.TestCase):
    def test_keys_unique_and_stable(self):
        keys=[e[0] for e in mod.ENTRIES]
        self.assertEqual(keys,[str(i) for i in range(1,9)]+["g","9","10","11","12","13","14","15","l","k","16","17","18","19","20"])
    def test_filter(self):
        self.assertTrue(any(e[0]=="k" for e in mod.ENTRIES if mod.matches(e,"kbd")))
        self.assertFalse(any(mod.matches(e,"zzzz") for e in mod.ENTRIES))
    def test_render_one_screen(self):
        lines=mod.render().splitlines()
        self.assertLess(len(lines),48)
        self.assertIn("Keyboard",mod.render())
if __name__=="__main__": unittest.main()
