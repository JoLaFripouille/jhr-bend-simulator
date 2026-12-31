"""Présélection angulaire pour une ligne fixe, catalogue LVD Tooling Essentials p. 38."""
from functools import lru_cache
from pathlib import Path
import json

# Matrices simples H90, les références sont distinctes même à ouverture identique.
DIES_BY_ANGLE={
    30:{6:"TP00077",8:"TP00081",10:"TP00085",12:"TP00089",16:"TP00097",
        20:"TP00105",24:"TP00109",30:"TP00113",40:"TP00125",50:"TP00131"},
    78:{6:"TP00079",8:"TP00083",10:"TP00087",12:"TP00091",16:"TP00099",
        20:"TP00107",24:"TP00111",30:"TP00117",40:"TP00129",50:"TP00135",
        60:"TP00140",80:"TP00148",100:"TP00155"}}


def die_labels():
    return {ref:f"V{v} R{4 if v==50 else max(.8,min(5,v*.1)):g} {angle}°".replace(".",",")
            for angle,table in DIES_BY_ANGLE.items() for v,ref in table.items()}


@lru_cache(maxsize=1)
def punches():
    data=json.loads(Path(__file__).with_name("LVD.json").read_bytes())
    return [(ref,name,p["angle"],p["radius"]) for p in data["profiles"] if p["height"]==159
            for ref,name in p["refs"].items() if ref.startswith("TP") and name.endswith("W")]


def common_tools(design,rows,delta,*,references=False):
    angles=[180-abs(turn) for edge in design.edges for _,turn in edge]
    if not angles:return "",False
    target=round(min(angles),5)
    loaded=round(target-delta,5)
    v=design.v
    required=getattr(design,"max_bend_length",None)
    if required is None:
        required=max(sum(design.half[1-i//2]) for i,edge in enumerate(design.edges) if edge)
    def enough(kind,code):
        return sum(n*max(q-held,0) for k,r,n,q,held in rows if (k,r)==(kind,code))>=required
    preferred=getattr(design,"preferred_punch",None)
    pairs=[]
    for da,table in DIES_BY_ANGLE.items():
        if v not in table:continue
        die=table[v]
        for ref,name,pa,r in punches():
            if preferred and ref!=preferred:continue
            if r>design.r:continue
            stocked=bool(rows) and enough("Poinçon",ref) and enough("Matrice",die)
            limit=max(pa,da)
            # Une seule paire pour tous les angles. Une paire hors plage reste un diagnostic.
            rank=(max(0,limit-loaded),not stocked,-da,-pa,r,ref)
            pairs.append((rank,da,die,f"{name} R{r:g} {pa}° {ref} · V{v:g} {da}° {die}"))
    if references:
        if not pairs:return None
        rank,da,die,_=min(pairs)
        return rank[-1],da,die
    if not pairs:return f"V{v:g} · aucun couple référencé pour ce rayon",True
    (shortfall,missing,*_),_,_,pair=min(pairs)
    if shortfall:
        status=("⚠ Faisabilité à confirmer · retour estimé" if shortfall<=delta else "⚠ Angle de l’outil trop ouvert")
        if rows and missing:status+=" · stock insuffisant ou inconnu"
    elif rows and missing:
        status="⚠ Longueurs disponibles insuffisantes ou inconnues"
    else:
        status="Couple commun proposé · "+("longueurs cumulées disponibles" if rows else "stock inconnu")
    return (f"{status}\n{pair}\nMini {target:g}° · sous charge {loaded:g}° (hyp. −{delta:g}°)",
            bool(shortfall or (rows and missing)))

# Scénarios de comparaison à 90°, sans calibration machine.
SPRING_DEFAULT=(2,"Matière hors table · 2° par défaut")
SPRING_HIGH={
    "Acier S235JRG2":(2,"S235 · Koventor"),
    "Acier S355J2G3":(3,"S355 · Koventor"),
    "Inox 304":(5,"304 · Koventor"),
    "Inox 316":(5,"304/316 · CNDY Press"),
    "Aluminium 5754 H22 (< 4 mm)":(4,"5754 · état non précisé · Koventor"),
    "Aluminium 5083 H111":(6,"5083 H111 · référence 2 mm · Ganesh"),
}


MATRICES={16:("TP00099",25,13),20:("TP00107",30,16),24:("TP00111",32,19)}

def die_section(opening,die_angle):
    import numpy as np
    v=opening/2
    half=MATRICES.get(opening,(None,max(20,opening+10)))[1]/2
    slope=np.tan(np.deg2rad(die_angle/2))
    # Une pointe théorique sous la semelle rendrait la section auto-sécante.
    root=((0,-v/slope),) if v/slope<90 else ((v-89*slope,-89),(89*slope-v,-89))
    return ((-half,-90),(half,-90),(half,0),(v,0),*root,(-v,0),(-half,0)),half
