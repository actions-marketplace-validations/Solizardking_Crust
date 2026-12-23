import unittest
from random import Random
from conformance.nat_equality.check import check
def goal(a,b):
    return {"schema":"crust/nat-poly-equality/v1","left":a,"right":b}
class TestEquality(unittest.TestCase):
    def test_identities(self):
        for a,b in [(["+","x",0],"x"),(["*","x",0],0),(["+","x","y"],["+","y","x"]),(["*","x",["+","y",1]],["+",["*","x","y"],"x"])]:
            self.assertTrue(check(goal(a,b)))
    def test_false(self):
        for a,b in [("x",["+","x",1]),(["*","x","x"],"x"),(0,1)]:
            self.assertFalse(check(goal(a,b)))
    def test_unsupported(self):
        for x in [True,-1,["-","x",1],["+",1],["*",["*",2]],"bad variable"]:
            with self.assertRaises(ValueError): check(goal(x,x))
    def test_generated(self):
        r=Random(189)
        for _ in range(256):
            a,b,c=(r.randrange(10000) for _ in range(3))
            self.assertTrue(check(goal(["*",a,["+",b,c]],["+",["*",a,b],["*",a,c]])))
            self.assertFalse(check(goal(["+",a,b],a+b+1)))
if __name__=="__main__": unittest.main()
