P={"sonnet":(2,10,2.5,.1),"haiku":(.1,.5,.125,.01)}
def c(m,read=0,write=0,unc=0,out=0):
    i,o,w,r=P[m]; return (read*r+write*w+unc*i+out*o)/1e6
def res(m,extra_out=0): return c(m,read=12000,write=2000,out=120+extra_out)+c(m,read=14000,unc=60,out=450)
def narr(m,full=True,extra=0): return c(m,read=5000,write=1500,out=330+extra) if full else c(m,read=3000,unc=1200,out=220)
intent=0.4*c("haiku",read=1000,unc=500,out=120)
easy=narr("haiku",False)
med=res("sonnet")+narr("sonnet")
hard_lo=med
hard_hi=res("sonnet",extra_out=1500)+narr("sonnet",extra=200)   # hard turns with ~1.5k thinking tokens + longer scene
for name,h in (("hard = medium",hard_lo),("hard with thinking",hard_hi)):
    blend=0.4*easy+0.5*med+0.1*h+intent
    print(f"{name}: easy ${easy:.5f} med ${med:.5f} hard ${h:.5f} blended ${blend:.5f}")
    for turns in (300,600,1500,1800,4500): print(f"   {turns} turns ${blend*turns:.2f}")
