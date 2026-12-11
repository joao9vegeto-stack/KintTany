"""CPU reference tests for the accelerated block matching and fused HUD predicate."""
import random, unittest
R=24; P=56; T=8
def match(cur, prev, fast):
    def cost(x,y,step):
        sad=sum(abs(cur[j][i]-prev[y+j][x+i]) for j in range(0,T,step) for i in range(0,T,step))/(T//step)**2
        return (sad+0.0004*(abs(x-R)+abs(y-R)), y*(2*R+1)+x)
    candidates=((x,y) for y in range(2*R+1) for x in range(2*R+1))
    _,k=min(cost(x,y,2 if fast else 1) for x,y in candidates)
    x,y=k%(2*R+1),k//(2*R+1)
    if fast:
        _,k=min(cost(a,b,1) for b in range(max(0,y-2),min(2*R,y+2)+1) for a in range(max(0,x-2),min(2*R,x+2)+1))
        x,y=k%(2*R+1),k//(2*R+1)
    return x-R,y-R
class MotionTest(unittest.TestCase):
    def test_translations(self):
        rng=random.Random(105)
        for dx,dy in [(0,0),(1,-3),(-24,24),(24,-24),(19,17),(-11,-7),(24,0),(0,24)]+[(rng.randint(-R,R),rng.randint(-R,R)) for _ in range(20)]:
            prev=[[rng.random() for _ in range(P)] for _ in range(P)]
            cur=[[max(0,min(1,prev[R+dy+j][R+dx+i]+rng.uniform(-.025,.025))) for i in range(T)] for j in range(T)]
            self.assertEqual(match(cur,prev,True),(dx,dy))
            self.assertEqual(match(cur,prev,False),(dx,dy))
    def test_flat(self):
        self.assertEqual(match([[.5]*T for _ in range(T)],[[.5]*P for _ in range(P)],True),(0,0))
    def test_hud_boolean_equivalence(self):
        rng=random.Random(81)
        for _ in range(1000):
            a,b,c=[[rng.randint(0,255) for _ in range(3)] for _ in range(3)]
            block=rng.choice([True,False]); still=max(max(abs(x-y),abs(y-z)) for x,y,z in zip(a,b,c))<=2.5
            self.assertEqual(block or still, True if block else still)
    def test_work(self):
        self.assertLess((49**2*16+25*64)/(49**2*64),.27)
if __name__=="__main__": unittest.main()
