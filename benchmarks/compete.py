# $/MTok: in, out, cache_write(5m), cache_read. Anthropic platform page 2026-11-01; DeepSeek off-peak per research notes.
P={"opus":(4,20,5,.2),"sonnet":(2,10,2.5,.1),"haiku":(.1,.5,.125,.01),"dsflash":(.15,.6,.15,.003)}
def c(m,read=0,write=0,unc=0,out=0):
    i,o,w,r=P[m]; return (read*r+write*w+unc*i+out*o)/1e6
def resolver(m): return c(m,read=12000,write=2000,out=120)+c(m,read=14000,unc=60,out=450)
def narr(m,full=True): return c(m,read=5000,write=1500,out=330) if full else c(m,read=3000,unc=1200,out=220)
intent=0.4*c("haiku",read=1000,unc=500,out=120)
stacks={
 "S0 section 20 (Sonnet/Opus resolver, Sonnet narrator)": 0.45*resolver("sonnet")+0.15*resolver("opus")+0.6*narr("sonnet")+0.4*narr("haiku",False)+intent,
 "S1 Haiku-first (Haiku resolver+narrator; Sonnet resolver+narrator on 10% high-stakes)": 0.5*(resolver("haiku")+narr("haiku"))+0.1*(resolver("sonnet")+narr("sonnet"))+0.4*narr("haiku",False)+intent,
 "S2 S1 but Sonnet narrator on all full turns": 0.5*(resolver("haiku")+narr("sonnet"))+0.1*(resolver("sonnet")+narr("sonnet"))+0.4*narr("haiku",False)+intent,
 "S3 DeepSeek Flash everywhere (off-peak; x2 at peak)": 0.6*(resolver("dsflash")+narr("dsflash"))+0.4*narr("dsflash",False)+intent,
}
for k,v in stacks.items(): print(f"{k}: ${v:.5f}/turn  1,500 turns=${v*1500:.2f}")
s1=stacks[list(stacks)[1]]
print("\nPlan economics on S1 (store fee 30% app / 5% web):")
for price,turns in ((0,900),(5.99,600),(5.99,1500),(11.99,1500),(11.99,4500)):
    cost=turns*s1; 
    for fee in (.30,.05):
        net=price*(1-fee); print(f"  ${price:>5} {turns:>5} turns/mo fee {int(fee*100)}%: model ${cost:.2f}, net rev ${net:.2f}, margin ${net-cost:.2f}")
print("\nOOC equivalent spend (est $0.03-0.33/reply):", [f"{t} turns ${t*.03:.0f}-${t*.33:.0f}" for t in (600,1500)])
