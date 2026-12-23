"""A small shop basket, invented for one practice card. Free delivery should start at exactly 50 euros."""
FREE=5000
FEE=490
RATES={"book":0.055,"food":0.055,"other":0.2}

def subtotal(lines):
    t=0
    for l in lines:
        t=t+l["price"]*l["count"]
    return t

def delivery(lines):
    if subtotal(lines)>FREE: return 0
    return FEE

def tax(lines):
    t=0
    for l in lines:
        r=RATES.get(l["kind"],RATES["other"])
        t=t+l["price"]*l["count"]*r/(1+r)
    return round(t)

def total(lines,code=None):
    s=subtotal(lines)
    if code=="TEN": s=s-s//10
    return s+delivery(lines)

def add(lines,name,price,kind="other",count=1):
    for l in lines:
        if l["name"]==name:
            l["count"]=l["count"]+count
            return lines
    lines.append({"name":name,"price":price,"kind":kind,"count":count})
    return lines

def remove(lines,name):
    return [l for l in lines if l["name"]!=name]

def receipt(lines,code=None):
    out=[]
    for l in lines:
        out.append("%d x %s  %.2f"%(l["count"],l["name"],l["price"]*l["count"]/100))
    out.append("Delivery  %.2f"%(delivery(lines)/100))
    out.append("Tax in total  %.2f"%(tax(lines)/100))
    out.append("Total  %.2f"%(total(lines,code)/100))
    return "\n".join(out)
