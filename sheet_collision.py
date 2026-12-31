"""Intersections volumiques de la tôle créée avec les profils montés."""
import numpy as np
from manifold3d import CrossSection, Manifold, Mesh64, Error
from collision import TOLERANCE


def prism(profile, span):
    poly=np.asarray(profile,float)
    if np.sum(poly[:,0]*np.roll(poly[:,1],-1)-poly[:,1]*np.roll(poly[:,0],-1))<0:
        poly=poly[::-1]
    section=CrossSection([poly]).offset(-TOLERANCE)
    a,b=span
    if section.is_empty() or b-a<=2*TOLERANCE:
        raise ValueError("Profil d’outil non contrôlable")
    return section.extrude(b-a-2*TOLERANCE).transform(
        ((0.,0.,1.,a+TOLERANCE),(1.,0.,0.,0.),(0.,1.,0.,0.)))


def horn_pair(solid,span,height):
    """Dégagements des deux extrémités, suivant le profil simplifié de horns.py."""
    from horns import horn_outline
    section=CrossSection([np.array(horn_outline(height,"10W"),float)])
    if section.is_empty():
        section=CrossSection([np.array(horn_outline(height,"10W"),float)[::-1]])
    cutter=section.extrude(200)
    for x,sign in zip(span,(1,-1)):
        solid=solid-cutter.transform(((sign,0.,0.,x),(0.,0.,1.,-100.),(0.,1.,0.,0.)))
    return solid


class ToolCheck:
    def __init__(self,trial,span=None):
        layout=getattr(trial.part,"layout",None)
        if layout is None:
            span=span or (trial.segments[0][0][0],trial.segments[-1][0][1])
            self.stations=((span[0],(span[1]-span[0],)),)
        else:
            self.stations=tuple((start,tuple(sizes)) for start,sizes in layout.stations)
            if not self.stations or any(not sizes or any(s<=0 for s in sizes)
                                        for _,sizes in self.stations):
                raise ValueError("Montage sans longueur d’outil exploitable.")
        # Les segments jointifs forment un poste, mais les intervalles entre
        # postes doivent rester vides, y compris pendant les transferts.
        self.spans=tuple((start,start+sum(sizes)) for start,sizes in self.stations)
        def mounted(profiles):
            solid=prism(profiles[0],self.spans[0])
            for profile,other in zip(profiles[1:],self.spans[1:],strict=True):
                solid=solid+prism(profile,other)
            return solid
        tools=getattr(layout,"tools",None)
        if tools is None:tools=[None]*len(self.spans)
        if len(tools)!=len(self.spans):
            raise ValueError("Nombre de couples d’outils différent du nombre de lignes.")
        self.tools=tuple(tuple(tool) if tool is not None else None for tool in tools)
        sections={}
        for tool in self.tools:
            if tool in sections:continue
            if tool is None:
                sections[tool]=trial.profile["section"],trial.die_shape()[0]
            else:
                from tool_angles import die_section
                punch,angle,die,opening=tool
                if punch not in trial.profiles:
                    raise ValueError(f"Poinçon {punch} inconnu.")
                sections[tool]=trial.profiles[punch]["section"],die_section(opening,angle)[0]
        self.punch=mounted([sections[tool][0] for tool in self.tools])
        self.die=mounted([sections[tool][1] for tool in self.tools])
        self.machine=()
        if getattr(getattr(trial.part,"seq",None),"graph",None) is not None:
            # Mêmes sections et portées que Trial.mount et ses deux tabliers.
            # La queue suit les postes, le porte-poinçon couvre aussi les vides.
            from lvd import holder_section, mounting, rectangle
            beam=(-1500,1500)
            tang=[(y,z+159) for y,z in mounting("10W")[0]]
            bodies=(("queue du poinçon",mounted([tang]*len(self.spans)),True),
                    ("porte-poinçon",prism(holder_section("10W",159),beam),True),
                    ("tablier supérieur",prism(rectangle(108,214,282),beam),True),
                    ("tablier inférieur",prism(rectangle(120,-200,-90),beam),False))
            self.machine=tuple((name,body,mobile,body.bounding_box()) for name,body,mobile in bodies)
        if len(self.spans)==1 and trial.horns.isChecked():
            self.punch=horn_pair(self.punch,self.spans[0],159)
        self.flips=set(getattr(trial,"punch_flips",()))
        self.order=tuple(trial.order)
        self.notes={}
        self.faces=trial.part.tri
        self.face_ids=np.arange(len(self.faces),dtype=np.uint64)+(1<<28)
        self.hits={}
        self.paths={}
        self.pivots={}
        self.lateral={}
        self.side_lift={}

    def check(self,points,tip,i=0):
        if points[:,2].max()<tip+self.punch.bounding_box()[2] and points[:,2].min()>self.die.bounding_box()[5]:
            return {}
        return self.intersections(self.solid(points),tip,i)

    def solid(self,points):
        sheet=Manifold(Mesh64(np.ascontiguousarray(points),self.faces,face_id=self.face_ids))
        if sheet.status()!=Error.NoError or sheet.is_empty():
            raise ValueError("Maillage non contrôlable")
        return sheet

    def intersections(self,sheet,tip,i=0):
        punch=self.punch.mirror((0,1,0)) if self.order[i] in self.flips else self.punch
        result={}
        tools=[("matrice",self.die),("poinçon",punch.translate((0,0,tip)))]
        if self.machine:
            x0,y0,z0,x1,y1,z1=sheet.bounding_box()
            for name,body,mobile,(left,back,bottom,right,front,top) in self.machine:
                dz=tip if mobile else 0
                if (z1<=bottom+dz or z0>=top+dz or y1<=back or y0>=front
                        or x1<=left or x0>=right):continue
                tools.append((name,body.translate((0,0,dz)) if mobile else body))
        for name,tool in tools:
            overlap=sheet^tool
            if overlap.status()!=Error.NoError:
                raise ValueError("Intersection non calculée")
            if overlap.volume()>1.e-6:
                result[name]=overlap
        return result

    @staticmethod
    def rotate(points,angle):
        co,si=np.cos(angle),np.sin(angle)
        return points@np.array([[1.,0.,0.],[0.,co,si],[0.,-si,co]])

    def folded_contacts(self,points,tip,folded,i=0):
        # Reprojeter les fragments de peau touchés via leur triangle d'origine.
        for solid in self.check(points,tip,i).values():
            mesh=solid.to_mesh64()
            ids=np.asarray(mesh.face_id,dtype=np.int64)-(1<<28)
            for n in np.flatnonzero((ids>=0)&(ids<len(self.faces))):
                face=self.faces[ids[n]]
                a,b,c=points[face]
                patch=mesh.vert_properties[mesh.tri_verts[n],:3]
                uv=np.linalg.lstsq(np.stack((b-a,c-a),axis=1),(patch-a).T,rcond=None)[0]
                x,y,z=folded[face]
                yield x+uv.T@np.stack((y-x,z-x))

    def motion(self,points,tip,i,t,gap):
        from handling import ease
        path=self.paths.get((i,t>75))
        if not path or gap<=0:
            return points,tip+(151-tip)*gap
        # En approche, parcourir le trajet inverse du dégagement.
        guard,shift,lift=path
        if t>75 and i in self.pivots:
            angle,lead=self.pivots[i]
            rise=ease(gap*5)
            turn=ease((gap-.2)/.4)
            pull=ease((gap-.6)/.25)
            opening=ease((gap-.85)/.15)
            height=tip+(lift+guard)*rise
            y=lead*turn+(shift-lead)*pull
            return self.rotate(points,angle*turn)+[0,y,lift*rise],height+(151-height)*opening
        # Répartir le temps selon les courses verticales et horizontales.
        travel=gap*(151-tip+abs(shift))
        rise=ease(travel/(guard+lift))
        slide=ease((travel-guard-lift)/abs(shift))
        opening=ease((travel-guard-lift-abs(shift))/(151-tip-guard-lift))
        height=tip+(guard+lift)*rise
        return points+[0,shift*slide,lift*rise],height+(151-height)*opening

    def transfer(self,points,i,u,move):
        from handling import ease
        if i in self.lateral:
            dx,dy=self.lateral[i]
            v=min(u,1-u)
            if v<.23:
                # Lever juste au-dessus du V, dégager la pièce latéralement,
                # puis rejoindre la même pose de rotation en avant de la presse.
                base=move.at(0 if u<.5 else 1)
                shift=dx if u<.5 else dy
                if shift:
                    rise=self.side_lift.get((i,int(u>=.5)),12.)
                    return base+[shift*ease((v-.03)/.08)*(1-ease((v-.19)/.04)),
                                 move.clearance*ease((v-.11)/.08),
                                 rise*ease(v/.03)+(move.lift-rise)*ease((v-.11)/.08)]
        # Raccorder le retrait avant la rotation et la présentation après.
        for key,v in (((i,True),u),((i+1,False),1-u)):
            if key in self.paths and v<.23:
                _,shift,lift=self.paths[key]
                if key[1] and i in self.pivots:
                    angle,_=self.pivots[i]
                    # Sortie à plat, puis raccord à la rotation de manutention.
                    base=move.at(0)
                    turn=ease((v-.12)/.07)
                    pull=ease(v/.12)
                    end=move.at(.23)-base
                    return (self.rotate(base,angle*(1-turn))
                            +[0,shift*(1-pull),lift*(1-turn)+move.lift*turn]
                            +[0,end[0,1]*ease((v-.19)/.04),0])
                points=points+[0,shift*(1-ease((v-.06)/.17)),lift*(1-ease(v/.06))]
        return points

    def try_path(self,trial,i,phase,contact_gap):
        release=phase>75
        key=i,release
        # Préférer le retrait le plus court, puis la garde la plus proche
        # de la moitié de la course précédant le contact observé.
        layout=getattr(trial.part,"layout",None)
        tool=self.tools[layout.indices[i]] if layout is not None else None
        height=trial.opening if tool is None else tool[3]
        lift=max(0.,5.-trial.pose(i,180-trial.targets[i])[0][:,2].min()) if release else 0.
        samples={}
        def clear(t):
            if t not in samples:
                a,gap=trial.bend_phase(i,t)
                samples[t]=(*trial.pose(i,a),gap)
            points,tip,gap=samples[t]
            return not self.check(*self.motion(points,tip,i,t,gap),i)

        j=i if release else i-1
        def connection():
            if 0<=j<len(trial.moves):
                for n in range(26):
                    u=n/110 if release else 1-n/110
                    if self.check(self.transfer(trial.moves[j].at(u),j,u,trial.moves[j]),151,j):
                        return False
            return True

        start,end=(75,90) if release else (0,20)
        small=(2,-2,5,-5,10,-10) if release and i==len(trial.targets)-1 else ()
        for shift in (*small,height,2*height,4*height):
            for fraction in (.5,.7,.3):
                guard=contact_gap*fraction
                if guard<=0 or guard+lift+trial.part.thickness>=151:continue
                self.paths[key]=(guard,shift,lift)
                if (clear(phase) and all(clear(t) for t in range(start,end+1))
                        and all(clear(t/4) for t in range(start*4+1,end*4) if t%4) and connection()):
                    return True
                del self.paths[key]
        if not release:return False
        # Basculer le pan le plus long à l'horizontale avant de dégager
        # les retours pris sous les extrémités du poinçon.
        final,_=trial.pose(i,180-trial.targets[i])
        direction=1 if final[:,1].max()>=-final[:,1].min() else -1
        angle=-direction*np.radians((180-trial.targets[i])/2)
        flat=self.rotate(final,angle)
        lead=-direction*max(height,-(direction*final[:,1]).min())
        shift=-direction*((direction*flat[:,1]).max()+max(height,15.))
        if shift<0:
            stop=max(z for _,_,z in trial.locate(i))
            lift=max(lift,stop+26+5-min(final[:,2].min(),flat[:,2].min()))
        for factor in (.4,.25,.6):
            guard=contact_gap*factor
            if guard+lift+trial.part.thickness>=151:continue
            self.paths[key]=(guard,shift,lift)
            self.pivots[i]=(angle,lead)
            if (all(clear(t) for t in np.linspace(75,90,121)) and connection()):
                return True
            del self.paths[key],self.pivots[i]
        return False

    def check_turn(self,trial,i):
        move=trial.moves[i]
        # Contrôler le mouvement réellement affiché, détours compris.
        samples=dict.fromkeys([55,15,95,33,77,*range(1,110)])
        for k in samples:
            u=k/110
            points=self.transfer(move.at(u),i,u,move)
            hits=self.check(points,151,i)
            if hits:
                if getattr(trial.part,"layout",None) and (u<.23 or u>.77):
                    if self.side_exit(trial,i,move):return
                self.hits[i]=(i*200+90+k,tuple(hits))
                self.notes[i]=f"Retournement {i+1} → {i+2}"
                return

    def side_exit(self,trial,i,move):
        layout=trial.part.layout
        shifts=[0.,0.]
        for side in (0,1):
            base=move.at(side)
            start,sizes=layout.stations[layout.indices[i+side]]
            lateral=[start-base[:,0].max()-10,start+sum(sizes)-base[:,0].min()+10]
            options=[0.,*sorted(lateral,key=lambda dx:abs(start+sum(sizes)/2+dx))]
            # Une aile peut descendre sous le V. Essayer de la dégager
            # entièrement avant la translation au bout du tablier.
            rises=dict.fromkeys((12.,max(12.,5.-base[:,2].min())))
            for dx,rise in [(0.,12.)]+[(d,h) for h in rises for d in options[1:]]:
                if dx and (i+side,not side) in self.paths:continue
                self.side_lift[i,side]=rise
                shifts[side]=dx
                self.lateral[i]=tuple(shifts)
                def clear(k):
                    u=1-k/110 if side else k/110
                    return not self.check(self.transfer(move.at(u),i,u,move),151,i)
                if all(clear(k) for k in range(1,26)):break
            else:
                self.lateral.pop(i,None)
                return False
        for k in range(26,85):
            u=k/110
            if self.check(self.transfer(move.at(u),i,u,move),151,i):
                self.lateral.pop(i,None)
                return False
        return True

    def scan(self,trial,previous=None,progress=None,*,limit=None):
        from croquage_orders import turns
        changes=turns(trial.part)
        if getattr(getattr(trial.part,"seq",None),"paired",False):
            changes=set(range(len(trial.order)-1))
        full=(getattr(trial,"full_cycle",False) or len(trial.order)==2 or bool(self.machine)
              or getattr(trial.part,"layout",None) is not None)
        if full:changes=set(range(len(trial.order)-1))
        if changes:previous=None
        from sheet_contacts import FoldContacts
        # À ordre et poses inchangés, le poinçon ne modifie pas les contacts entre pans.
        cached=previous.folds if previous else getattr(self,"fixed_folds",None)
        self.folds=cached if cached is not None else FoldContacts(trial.part.seq)
        indices=list(range(len(trial.targets)))
        if previous is not None:
            # Montage identique sauf enlèvement de matière aux deux bouts
            # du poinçon. Garder les poses déjà libres et les contacts matrice.
            indices=[i for i,(_,tools) in previous.hits.items() if "poinçon" in tools]
            self.hits={i:v for i,v in previous.hits.items() if i not in indices}
            self.notes={i:v for i,v in previous.notes.items() if i not in indices}
            self.paths={k:v for k,v in previous.paths.items() if k[0] not in indices}
            self.pivots={i:v for i,v in previous.pivots.items() if i not in indices}
        # Les trajectoires corrigées dépendent des poses des deux plis voisins.
        if changes:
            indices=list(dict.fromkeys([j for k in changes for j in (k,k+1)]+indices))
        done=set()
        for n,i in enumerate(indices):
            if progress:
                title="Bigornes" if previous is not None else "Contrôle des collisions"
                progress(f"{title} · pli {i+1}/{len(trial.targets)}",
                         78+int(20*n/len(indices)) if previous is not None else 8+int(88*n/len(indices)))
            if cached is None:self.folds.scan(trial,i)
            angle=trial.targets[i]
            last_angle=None
            solid=None
            # Un retour peut accrocher une arête du poinçon entre deux images.
            release=(n/4 for n in range(301,361)) if full or getattr(trial.part.design,"step_mesh",None) else range(76,91)
            stroke=(*range(21,45),*range(46,70)) if full else ()
            # Réutilisation locale au même montage, même ordre et même présentation.
            # Un retrait corrigé dépend aussi du transfert et reste à recalculer.
            cache=getattr(self,"clear_strokes",None)
            if cache is not None:
                key=(self.stations,self.tools,trial.station_center(i),self.order,i,self.order[i] in self.flips)
            phases=() if cache is not None and key in cache else (20,45,70,*stroke,*range(19,-1,-1),*release)
            for phase in phases:
                a,gap=trial.bend_phase(i,phase)
                if last_angle!=a:
                    points,tip=trial.pose(i,a)
                    last_angle=a
                    solid=None
                moving,z=self.motion(points,tip,i,phase,gap)
                if moving is points:
                    if solid is None:solid=self.solid(points)
                    hits=self.intersections(solid,z,i)
                else:
                    hits=self.check(moving,z,i)
                if (tuple(hits)==("poinçon",) and (phase<20 or phase>75)
                        and (i,phase>75) not in self.paths
                        and self.try_path(trial,i,phase,(151-tip)*gap)):
                    continue
                if hits:
                    self.hits[i]=(i*200+phase,tuple(hits))
                    if phase==70 and not self.check(*trial.pose(i,180-angle),i):
                        self.notes[i]="Surpliage estimé uniquement · à confirmer"
                    elif phase<20:self.notes[i]="Approche du poinçon"
                    elif phase>75:self.notes[i]="Remontée du poinçon"
                    elif phase==20 and "matrice" in hits:
                        self.notes[i]=self.setback(trial,i,hits["matrice"])
                    break

            if cache is not None and i not in self.hits and not any(k[0]==i for k in self.paths):
                cache.add(key)
            done.add(i)
            for k in (i-1,i):
                if k in changes and k in done and k+1 in done and k not in self.hits:
                    self.check_turn(trial,k)
            if limit is not None and len(self.hits)+len(self.folds.events)>=limit:
                return False
        return True

    def cleared_by_horns(self,trial):
        """Comparer les mêmes poses des plis en conflit, sans modifier la pièce."""
        from copy import copy
        if len(self.spans)!=1:return []
        candidates=[i for i,(_,hits) in self.hits.items() if "poinçon" in hits]
        if not candidates:return []
        alternative=copy(self)
        alternative.punch=horn_pair(self.punch,self.spans[0],159)
        cleared=[]
        for i in candidates:
            target=180-trial.targets[i]
            loaded=target+trial.spring.value()
            angles=np.unique(np.r_[np.linspace(0,loaded,13),target])
            if all(not alternative.check(*trial.pose(i,a),i) for a in angles):
                cleared.append(i+1)
        return cleared

    def setback(self,trial,i,overlap):
        """Comparer une rive raccourcie par pas de 0,1 mm à la mise en position."""
        from copy import deepcopy
        from sheet_press import SheetPress
        part=trial.part
        side,_=part.order[i]
        dim,end=divmod(side,2)
        lo,_,_,hi,_,_=overlap.bounding_box()
        if lo<=0<=hi:return ""
        # Identifier la rive de la pièce par sa position réelle dans la presse.
        pts,_=trial.pose(i,0)
        if part.seq.anchors is not None or getattr(part.seq,"graph",None):return ""
        candidates=[s for s in (2*(1-dim),2*(1-dim)+1) if part.design.edges[s]]
        if not candidates:return ""
        def gap(s):
            x=pts[part.seq.groups[s],0]
            return max(0,x.min()-hi,lo-x.max())
        s=min(candidates,key=gap)
        if gap(s)>.01:return ""
        from functools import lru_cache
        @lru_cache(maxsize=None)
        def clears(tenths):
            d=deepcopy(part.design)
            for j in range(len(d.edges[s])):
                key=f"{s}/{j}/{end}"
                d.trims[key]=d.trims.get(key,0)-tenths/10
            try:
                test=SheetPress(d,part.cuts,part.corners)
                if not np.array_equal(test.tri,self.faces):return False
                p,tip=test.press(test.order[:i],test.order[i],0,trial.opening)
                p[:,:2]*=-1
                return not self.check(p,tip,i)
            except (RuntimeError,ValueError):return False
        a,b=0,10
        while b<10*part.design.base[dim] and not clears(b):
            a,b=b,2*b
        if not clears(b):return ""
        while b-a>1:
            m=(a+b)//2
            if clears(m):b=m
            else:a=m
        name=("X-","X+","Y-","Y+")
        extra=10  # 1 mm de marge sur le retrait estimé, en dixièmes.
        if not clears(b+extra):return "Retrait avec marge à vérifier"
        return (f"Rive {name[s]} côté {name[side]} · retrait simulé {(b+extra)/10:.1f} mm "
                f"({b/10:.1f} + 1 mm de marge) à la mise en position").replace(".",",")
