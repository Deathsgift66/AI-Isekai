P={"sonnet":(2,10,2.5,.1),"haiku":(.1,.5,.125,.01)}
def c(m,read=0,write=0,unc=0,out=0):
    i,o,w,r=P[m]; return (read*r+write*w+unc*i+out*o)/1e6
# Conversation turn: cached static(6k)+scene(3k)+history(avg 2k) read; ~300 new tokens written (player line + last reply); ~150 out
def convo(m): return c(m,read=11000,write=300,out=150)
def convo_start(m): return c(m,write=9000)            # one-time per conversation scene
def convo_cold(m): return c(m,write=11300,out=150)    # cache expired after >5 min idle
# full pipeline turn (section 20/21 assumptions)
def res(m): return c(m,read=12000,write=2000,out=120)+c(m,read=14000,unc=60,out=450)
def narr(m,full=True): return c(m,read=5000,write=1500,out=330) if full else c(m,read=3000,unc=1200,out=220)
# fight exchange vs minor foes: code resolves, narrator writes ~120 tokens from cached scene block
def fight_minor(m): return c(m,read=9000,write=200,out=120)
intent=0.25*c("haiku",read=1000,unc=500,out=120)
for m in ("haiku","sonnet"):
    print(f"{m}: convo turn ${convo(m):.5f} | scene start ${convo_start(m):.4f} | cold resume ${convo_cold(m):.4f} | minor-fight exchange ${fight_minor(m):.5f}")
print(f"full pipeline turn: Haiku/Haiku ${res('haiku')+narr('haiku'):.5f}, Haiku res+Sonnet narr ${res('haiku')+narr('sonnet'):.5f}, Sonnet/Sonnet ${res('sonnet')+narr('sonnet'):.5f}")
# turn mix with scene modes: light 25%, conversation 40%, minor fight 10%, full 20%, hard 5%
def blend(conv_m, narr_m, hard_sonnet=True, start_every=10):
    conv=convo(conv_m)+convo_start(conv_m)/start_every
    full=res("haiku")+narr(narr_m)
    hard=res("sonnet")+narr("sonnet") if hard_sonnet else full
    return .25*narr("haiku",False)+.40*conv+.10*fight_minor(narr_m)+.20*full+.05*hard+intent
for label,args in (("Haiku everywhere (hard on Sonnet)",("haiku","haiku")),("Middle: Sonnet voice/narration, Haiku resolver",("sonnet","sonnet")),("Haiku conversation, Sonnet narration",("haiku","sonnet"))):
    b=blend(*args); print(f"{label}: ${b:.5f}/turn, 1,000 turns ${b*1000:.2f}")
