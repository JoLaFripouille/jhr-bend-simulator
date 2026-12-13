"""Plan A3 en millimètres, directement issu des solides de l’éditeur."""
from datetime import date
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from reportlab.lib.pagesizes import A3, landscape
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from sheet_export import _mesh, _bend_lines
from sheet_iso import iso_png


def num(v):
    return f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def label(c, x, y, text, size=3, width=100, font="Helvetica", left=False):
    size = min(size, width / max(.01, c.stringWidth(text, font, 1)))
    c.setFont(font, size)
    (c.drawString if left else c.drawCentredString)(x, y-size*.34, text)


def cartouche(c, d, rep, ext, page, revision="A"):
    c.saveState()
    c.translate(167, 8)
    c.setLineWidth(.23)
    c.rect(0, 0, 245, 26.5)
    for x, bottom, top in [(45,6.5,26.5),(70,6.5,21.5),(95,6.5,26.5),
                           (130,6.5,11.5),(165,6.5,21.5),(210,0,21.5)]:
        c.line(x,bottom,x,top)
    for y, start, end in [(6.5,0,210),(11.5,0,45),(11.5,95,210),
                           (16.5,0,210),(21.5,45,245)]:
        c.line(start,y,end,y)
    for x,y,s,w in [(1,21.5,"Affaire",42),(1,14,"N° affaire",42),
                    (1,9,"Date    "+date.today().strftime("%d/%m/%Y"),42),
                    (46,24,"Débit",47),(96,24,"Désignation    Tôle pliée",145),
                    (96,14,"Tôle    "+" × ".join(map(num, (*ext,d.t)))+" mm",67),
                    (96,9,"Matière  "+d.material,33),(131,9,"Finition",32),
                    (166,19,"Indice   "+revision+"     Feuille    "+page,42),
                    (166,14,"Dessinateur",42),(166,9,"Échelles indiquées   ·   A3",42)]:
        label(c,x,y,s,2.85,w,"Helvetica-Oblique",True)
    for x,s in [(57.5,"Repère"),(82.5,"Qté"),(130,"Profil")]:
        label(c,x,19,s,3,22,"Helvetica-Oblique")
    label(c,57.5,11.5,rep,5,23,"Helvetica-BoldOblique")
    label(c,105,3.25,"P L A N   D E   P L I A G E     –     T Ô L E",4.6,205,"Helvetica-Oblique")
    c.restoreState()


def dimension(c, x, y, span, value, vertical=False):
    c.saveState()
    c.translate(x,y)
    if vertical:
        c.rotate(90)
    c.setLineWidth(.16)
    c.line(0,-8,span,-8)
    for end, sign in ((0,1),(span,-1)):
        c.line(end,-1,end,-10)
        c.line(end,-8,end+sign*2,-7.55)
        c.line(end,-8,end+sign*2,-8.45)
    label(c,span/2,-5.7,num(value),3.1)
    c.restoreState()


def section_break(polys, extent, room, scale, manual=None):
    # Only shorten an uninterrupted pair of horizontal edges.
    if scale >= .5 and not manual:return None
    pts=np.vstack(polys)
    xs=np.unique(pts[:,0])
    edges=[(a,b) for poly in polys for a,b in zip(poly,np.roll(poly,-1,axis=0))]
    for i in np.argsort(np.diff(xs))[::-1]:
        left,right=xs[i:i+2]
        if right-left<extent[0]*.4:break
        mid=(left+right)/2
        cross=[(a,b) for a,b in edges if min(a[0],b[0])<mid<max(a[0],b[0])]
        if len(cross)!=2 or any(abs(a[1]-b[1])>1e-6 for a,b in cross):continue
        for factor in ([manual] if manual else (.5,1/3,.25,.2)):
            removed=extent[0]-room[0]/factor
            if factor<=scale or extent[1]*factor>room[1]:continue
            if removed>0 and (right-left-removed)*factor>=20:
                return factor,mid,removed,[a[1] for a,b in cross]
    return None


def interrupted_break(polys,extent,room,scale,section_info,manual):
    """Couper uniquement une zone de fond plat. Les trous hors rupture restent visibles."""
    from manifold3d import CrossSection
    d,axis=section_info
    lo,hi=-d.half[axis,0],d.half[axis,1]
    pts=np.vstack(polys)
    outside=pts[np.abs(pts[:,1])>d.t/2+1.e-5,0]
    if len(outside):
        lo=max(lo,max(outside[outside<0],default=lo))
        hi=min(hi,min(outside[outside>=0],default=hi))
    # Les deux lèvres de la rupture doivent traverser une seule épaisseur pleine.
    xs=np.unique(np.r_[lo,pts[(pts[:,0]>lo)&(pts[:,0]<hi),0],hi])
    for factor in ([manual] if manual else [.5,1/3,.25,.2]):
        removed=extent[0]-room[0]/factor
        if factor<=scale or extent[1]*factor>room[1] or removed<=0:continue
        margin=5/factor
        if hi-lo<removed+2*margin:continue
        intervals=[]
        for a,b in zip(xs,xs[1:]):
            if b-a<2*margin:continue
            mid=(a+b)/2
            levels=[]
            for poly in polys:
                x,y=poly.T
                cross=(x>mid)!=(np.roll(x,-1)>mid)
                levels.extend(y[cross])
            if len(levels)==2 and np.allclose(sorted(levels),[-d.t/2,d.t/2]):
                intervals.append((a+margin,b-margin))
        choices=[]
        for a,b in intervals:
            for u,v in intervals:
                start,stop=max(a,u-removed),min(b,v-removed)
                if start<=stop:choices.append(np.clip((lo+hi-removed)/2,start,stop))
        if not choices:continue
        left=min(choices,key=lambda x:abs(x+removed/2-(lo+hi)/2))
        right=left+removed
        slot=CrossSection.square((removed,extent[1]+2)).translate((left,pts[:,1].min()-1))
        clipped=(CrossSection(polys)-slot).simplify(.000001).to_polygons()
        return (factor,(left+right)/2,removed,[-d.t/2,d.t/2]),clipped
    return None,polys


def section_dims(c,d,axis,project,contours,scale):
    c.saveState()
    c.setLineWidth(.16)
    pts=np.vstack(contours)
    lo,hi=pts.min(0),pts.max(0)
    left,bottom=project(lo)
    right,top=project(hi)
    for end,sign in enumerate((-1,1)):
        side=2*axis+end
        heading=0.
        def pos(p):
            return project([sign*(d.half[axis,end]+p[0]),p[1]])
        for (length,turn),(a,b) in zip(d.edges[side],d.dimension_segments(side)):
            heading+=turn
            t=np.radians(heading)
            u=np.array([sign*np.cos(t),np.sin(t)])
            n=np.array([-u[1],u[0]])*sign*(-1 if turn>0 else 1)
            p,q=pos(a),pos(b)
            mid=(a+b)/2
            # The section may miss a trimmed flange entirely.
            physical=np.array([sign*(d.half[axis,end]+mid[0]),mid[1]])
            if np.any(physical<lo-d.t) or np.any(physical>hi+d.t):continue
            span=length*scale
            q=p+span*u
            dist=7.5
            outside=abs(u[1])>.999999 and abs(turn)==90
            if outside:
                n=np.array([sign,0.])
                dist=sign*((right if sign>0 else left)-p[0])+7
            for point in (p,q):
                start=.9
                if outside:
                    for poly in contours:
                        near=poly[np.abs(poly[:,1]-(point[1]-project([0,0])[1])/scale)<d.t+.01]
                        if len(near):
                            start=max(start, np.max((project(near)-point)@n)+.9)
                c.line(*(point+n*start),*(point+n*(dist+1.5)))
            f,g=p+n*dist,q+n*dist
            c.line(*f,*g)
            for point,v in ((f,u),(g,-u)):
                for k in (-1,1):c.line(*point,*(point+1.45*v+k*.34*n))
            c.saveState()
            c.translate(*((f+g)/2+n*2.35))
            rot=np.degrees(np.arctan2(u[1],u[0]))
            c.rotate(rot-180 if rot>90.01 else rot+180 if rot<-90.01 else rot)
            label(c,0,0,num(length),3.1)
            c.restoreState()
            if abs(abs(turn)-90)<1e-5:continue
            r=7 if abs(turn)>90 else 6
            center=p.copy()
            if abs(turn)>90:
                center=p+(u*(d.r+d.t)-(d.r+d.t/2)*u*np.tan(np.radians(abs(turn)/2)))*scale
            start=heading if sign>0 else 180-heading
            sweep=sign*np.sign(turn)*(180-abs(turn))
            c.arc(*(center-r),*(center+r),startAng=start,extent=sweep)
            angle=np.radians(start+sweep/2)
            v=np.array([np.cos(angle),np.sin(angle)])
            point=center+v*(r+3)
            if 0<abs(turn)<90 and abs(u[1])>.99:point+=np.array([-sign*2,3*np.sign(-u[1])])
            if abs(turn)>90:
                point=center+np.array([-sign*18,5 if u[1]>0 else -5])
                elbow=center+v*r+np.array([-sign*6,0])
                c.line(*(center+v*r),*elbow)
                c.line(*elbow,*(point+[sign*4,0]))
            label(c,*point,num(180-abs(turn))+"°",3.1)
    x0=project([-d.base[axis]/2,0])[0]
    x1=project([d.base[axis]/2,0])[0]
    dimension(c,x0,bottom-3,x1-x0,d.base[axis])
    if abs(hi[0]-lo[0]-d.base[axis])>.01:
        dimension(c,left,bottom-10,right-left,hi[0]-lo[0])
    c.restoreState()


def tools_block(c,d,stock):
    from tool_angles import common_tools, SPRING_HIGH, SPRING_DEFAULT, punches
    delta=SPRING_HIGH.get(d.material,SPRING_DEFAULT)[0]
    pair=d.mounted if hasattr(d,'mounted') else common_tools(d,stock,delta,references=True)
    punch,die="À définir","V"+num(d.v)
    if pair:
        from lvd import DATA
        from tool_angles import die_section
        punch,angle,ref=pair
        profile=next((row["section"] for row in DATA["profiles"] if row["height"]==159 and punch in row["refs"]),None)
        for cx,points,color in ((78,profile,(.96,.72,.36)),(93,die_section(d.v,angle)[0],(.31,.76,.64))):
            if points is None:continue
            pts=np.asarray(points,float)
            extent=np.ptp(pts,axis=0)
            factor=min(13/extent[0],19/extent[1])
            xy=(pts-(pts.min(0)+pts.max(0))/2)*factor+[cx,277]
            c.saveState()
            c.setLineWidth(.2)
            c.setFillColorRGB(*color)
            shape=c.beginPath()
            shape.moveTo(*xy[0])
            for point in xy[1:]:shape.lineTo(*point)
            shape.close()
            c.drawPath(shape,stroke=1,fill=1)
            c.restoreState()
        for code,name,pa,radius in punches():
            if code==punch:
                punch=f"{name} R{radius:g} {pa:g}° · {code}"
                break
        die+=f" · {angle}° · {ref}"
    for y,name,value in [(281,"Poinçon",punch),(275,"Matrice",die)]:
        label(c,14,y,name,3,16,"Helvetica-Bold",True)
        label(c,32,y,value,3,37,left=True)


def view(c, polys, center, room, title, top, solid=False, section_info=None, manual=None, heading=None):
    pts = np.vstack(polys)
    low, high = pts.min(0), pts.max(0)
    extent = high-low
    fit = min(room / np.maximum(extent,.001))
    scale = next((s for s in (5,2,1,.5,.4,.25,.2,.1,.05,.04,.025,.02,.01)
                  if s <= fit), 1/np.ceil(1/fit))
    gap=section_break(polys,extent,room,scale,manual) if solid else None
    if not gap and section_info and (manual or scale<.5):
        gap,polys=interrupted_break(polys,extent,room,scale,section_info,manual)
    if manual:
        scale=manual
        # Réserver les flèches et les cotes sur les deux rives, puis décaler la
        # vue si son centre automatique est trop près du bord de la feuille.
        half_w=(room[0] if gap else extent[0]*manual)/2
        half_h=extent[1]*manual/2
        margin=21 if solid else 30
        if manual<=0 or half_w+margin>210 or half_h+margin>148.5:
            raise ValueError("La vue cotée à cette échelle dépasse une feuille A3.")
        cx,cy=center
        mx,my=min(210,half_w+margin+9),min(148.5,half_h+margin+9)
        center=(np.clip(cx,mx,420-mx),np.clip(cy,my,297-my))
    if gap:
        scale,mid,removed,levels=gap
    ratio = f"{num(scale)}:1" if scale>=1 else "1:"+num(1/scale)
    heading(center[0],top,title+"     /     "+ratio,room[0]) if heading else label(c,center[0],top,title+"     /     "+ratio,3.6,room[0],"Helvetica-Bold")

    def project(p):
        delta=np.asarray(p)-(low+high)/2
        if gap:
            delta[...,0]+=np.where(np.asarray(p)[...,0]>mid,-removed/2,removed/2)
        return center + delta*scale

    c.saveState()
    path = c.beginPath()
    for poly in polys:
        points = project(poly)
        path.moveTo(*points[0])
        for point in points[1:]:
            path.lineTo(*point)
        path.close()
    c.setLineWidth(.26 if solid else .34)
    c.setFillGray(.4)
    c.drawPath(path,stroke=1,fill=int(solid),fillMode=0)
    c.restoreState()
    x,y = project(low)
    w,h = extent*scale
    if gap:
        w-=removed*scale
        bx=x+(mid-low[0]-removed/2)*scale
        bottom,top_y=sorted(y+(z-low[1])*scale for z in levels)
        cy=(bottom+top_y)/2
        c.saveState()
        c.setFillGray(1)
        c.rect(bx-3,bottom-.4,6,top_y-bottom+.8,fill=1,stroke=0)
        c.setLineWidth(.3)
        for xx in (bx-3,bx+3):
            c.lines([(xx,bottom-3,xx,cy-1.6),(xx,cy-1.6,xx+1,cy-.8),
                     (xx+1,cy-.8,xx-1,cy+.8),(xx-1,cy+.8,xx,cy+1.6),(xx,cy+1.6,xx,top_y+3)])
        c.restoreState()
    if section_info:
        section_dims(c,*section_info,project,polys,scale)
        return project,extent
    dimension(c,x,y-9,w,extent[0])
    if not solid or h>6:
        dimension(c,x+w+9,y,h,extent[1],True)
    return project,extent


UP=(.02,.31,.79)
DOWN=(.79,.075,.09)


def _notch_edge(poly, corner, signs, axis):
    """Prolonger le flanc droit de l'entaille jusqu'au bord avant le congé."""
    j=1-axis
    inward=(corner-poly)*signs
    on_edge=abs(inward[:,j])<1e-5
    ends=np.flatnonzero(on_edge & (np.roll(on_edge,1)|np.roll(on_edge,-1)))
    if not len(ends):return None
    start=ends[np.argmin(inward[ends,axis])]
    depth=inward[start,axis]
    step=-1 if on_edge[(start+1)%len(poly)] else 1
    i=start
    for count in range(len(poly)):
        k=(i+step)%len(poly)
        delta=inward[k]-inward[i]
        if delta[j]<=1e-6 or delta[axis]>1e-6:break
        if abs(delta[axis])<1e-6:
            # Un chanfrein isolé et un décrochement droit gardent leur cote.
            if count<2:break
            arc=inward[(start+step*np.arange(count+1))%len(poly)]
            radius=depth-inward[i,axis]
            distances=np.hypot(arc[:,axis]-depth,arc[:,j]-radius)
            if np.allclose(distances,radius,atol=.001,rtol=1e-4):
                return inward[i,axis]
            break
        i=k
    return depth


def corner_dimensions(c,polys,project):
    protected=[]
    # Measure setbacks from the ends of straight outside edges, ignoring relief arcs.
    poly=max(polys,key=lambda p:abs(np.dot(p[:,0],np.roll(p[:,1],1))-np.dot(p[:,1],np.roll(p[:,0],1))))
    low,high=poly.min(0),poly.max(0)
    c.saveState()
    c.setLineWidth(.16)
    for sx in (-1,1):
        for sy in (-1,1):
            signs=np.array([sx,sy])
            corner=np.where(signs>0,high,low)
            offsets=[_notch_edge(poly,corner,signs,axis) for axis in (0,1)]
            if None in offsets or min(offsets)<.01:continue
            if any(off>span*.49 for off,span in zip(offsets,high-low)):continue
            x,y=project(corner)
            px,py=project(corner-np.array([sx,sy])*offsets)
            for axis,(outer,inner,level,side,value) in enumerate(((x,px,y,sy,offsets[0]),(y,py,x,sx,offsets[1]))):
                c.saveState()
                if axis:
                    c.rotate(90)
                    level,side=-level,-side
                line=level+side*7
                c.line(outer,line,inner,line)
                for a,b in ((outer,inner),(inner,outer)):
                    c.line(a,level+side*.6,a,line+side*1.3)
                    for k in (-1,1):c.line(a,line,a+np.sign(b-a)*1.3,line+k*.3)
                mid=(outer+inner)/2
                text=num(value)
                reach=c.stringWidth(text,"Helvetica",2.95)/2+1
                # Réserver la valeur, la ligne de cote et les pointes des flèches.
                u0,u1=min(outer,inner,mid-reach)-.6,max(outer,inner,mid+reach)+.6
                v0,v1=sorted((line-side*.9,line+side*4.6))
                protected.append((-v1,u0,v1-v0,u1-u0) if axis else (u0,v0,u1-u0,v1-v0))
                label(c,mid,line+side*2.6,text,2.95)
                c.restoreState()
    c.restoreState()
    return protected


def section_marks(c,project,polys,sections):
    outline=project(np.vstack(polys))
    c.saveState()
    for axis,letter in enumerate("AB"):
        u=np.eye(2)[axis]
        v=np.array([-u[1],u[0]])
        origin=project([sections[1],sections[0]])
        lo,hi=outline[:,axis].min(),outline[:,axis].max()
        a=origin+u*(lo-origin[axis])
        b=origin+u*(hi-origin[axis])
        for pt,direction in ((a,-u),(b,u)):
            tip=pt+direction*26
            c.setLineWidth(.42)
            c.line(*(tip-direction*5),*tip)
            c.line(*(tip-v*6),*tip)
            for k in (-1,1):c.line(*tip,*(tip-v*2.7+u*k*.7))
            label(c,*(tip-v*9),letter,4,8,"Helvetica-Bold")
    c.restoreState()


def mark_bends(c, d, polys, project, ids, protected=()):
    c.saveState()
    targets = {}
    c.setLineWidth(.21)
    lines=d.step_lines if hasattr(d,'step_lines') else _bend_lines(d,polys,indexed=True)
    for key,a,b in lines:
        up = d.edges[key[0]][key[1]][1]>0
        c.setStrokeColorRGB(*(UP if up else DOWN))
        c.setDash([6,1,1,1] if up else [2,1],0)
        c.line(*project(a),*project(b))
        targets[key] = (project(a),project(b))
    c.setDash()
    c.setStrokeGray(0)
    outline = project(np.vstack(polys))
    # Aligner les bulles sur les plis. Seuls les groupes trop serrés
    # sont écartés, dans leur ordre géométrique, sans changer les numéros.
    for axis in (0,1):
        row=[]
        for key,(a,b) in targets.items():
            if key[0]//2!=axis:continue
            p=max((a,b),key=lambda pt:pt[1]) if axis==0 else min((a,b),key=lambda pt:pt[0])
            row.append((p[axis],key,p))
        row.sort(key=lambda item:item[0])
        groups=[]
        for i,(pos,_,_) in enumerate(row):
            groups.append((pos-9*i,1))
            while len(groups)>1 and groups[-2][0]>groups[-1][0]:
                x,n=groups.pop()
                y,m=groups.pop()
                groups.append(((x*n+y*m)/(n+m),n+m))
        places=[x for x,n in groups for _ in range(n)]
        for i,(_,key,p) in enumerate(row):
            location=places[i]+9*i
            q=(np.array([location,outline[:,1].max()+17]) if axis==0
               else np.array([outline[:,0].min()-17,location]))
            c.saveState()
            for x,y,w,h in protected:
                if np.any(np.maximum(p,q)<(x,y)) or np.any(np.minimum(p,q)>(x+w,y+h)):
                    continue
                clip=c.beginPath()
                clip.rect(-420,-297,1260,891)
                clip.rect(x,y,w,h)
                c.clipPath(clip,stroke=0,fill=0,fillMode=0)
            c.line(*p,*q)
            c.restoreState()
            v=(q-p)/max(.01,np.linalg.norm(q-p))
            normal=np.array([-v[1],v[0]])
            for k in (-1,1):c.line(*p,*(p+v*1.9+k*normal*.48))
            c.setFillGray(1)
            c.circle(*q,3.5,fill=1)
            c.setFillGray(0)
            label(c,*q,str(ids[key]),3.3,6,"Helvetica-Bold")
    c.restoreState()


def bend_table(c,d,rows):
    widths = [13,10,11,16,16,13]
    data = [("Repère","Côté","Sens","Angle int.","Cote ext.","Ri est.")]
    for (side,i),n in rows:
        length,turn = d.edges[side][i]
        data.append((f"Pli {n}",("X-","X+","Y-","Y+")[side],
                     "Haut" if turn>0 else "Bas",num(180-abs(turn))+"°",
                     num(length),num(d.r)))
    c.setLineWidth(.18)
    for i, row in enumerate(data):
        x,y = 301.5,180-i*5
        for w, text in zip(widths,row):
            c.setFillGray(.91 if not i else 1)
            c.rect(x,y,w,5,fill=int(i==0))
            c.setFillGray(0)
            label(c,x+w/2,y+2.5,text,2.85,w-2,"Helvetica-Bold" if not i or x==301.5 else "Helvetica")
            x += w


def export_pdf(path, d, cuts, corners, rep, sections=(0.,0.), stock=(), *, offsets=None, layers=False):
    if hasattr(d,'blank'):
        flat,pts,faces,body=d.blank,d.pts,d.faces,d.body
    else:
        _,_,flat = _mesh(d,cuts,corners,0)
        pts,faces,body = _mesh(d,cuts,corners,1)
    scales=(offsets or {}).get("scales",{})
    image = ImageReader(BytesIO(iso_png(pts,faces,(offsets or {}).get("orientation","Automatique"))))
    polys = flat.slice(0).simplify(1e-6).to_polygons()
    if not polys:
        raise ValueError("Contour du développé introuvable.")
    slices = [body.rotate((-90,0,0)).slice(-sections[0]),
              body.transform(((0.,1.,0.,0.),(0.,0.,1.,0.),(1.,0.,0.,0.))).slice(sections[1])]
    ids = {key:n for n,key in enumerate(d.bend_order(),1)}
    rows = list(ids.items())
    pages = max(1,(len(rows)+16)//17)
    path = Path(path)
    with TemporaryDirectory(dir=path.parent) as tmp:
        target = Path(tmp)/"plan.pdf"
        c = Canvas(str(target),pagesize=landscape(A3))
        c.setTitle("Plan de pliage · "+rep)
        c.setAuthor("")
        def begin(key):
            c.saveState()
            if not layers:c.translate(*(offsets or {}).get(key,(0,0)))

        def heading(key):
            def record(x,y,text,width):
                captions[key]=(x,y,text,width)
            return record

        def end():
            c.restoreState()
            if layers:
                c.showPage()
                c.scale(mm,mm)

        for page in range(1 if layers else pages):
            c.scale(mm,mm)
            c.setLineWidth(.35)
            captions={}
            begin('flat')
            project,ext = view(c,polys,(135,194),(214,104),"DÉVELOPPÉ",265,manual=scales.get("flat"),heading=heading("flat"))
            protected=corner_dimensions(c,polys,project)
            section_marks(c,project,polys,sections)
            mark_bends(c,d,polys,project,ids,protected)
            end()
            for i,section in enumerate(slices):
                begin('xy'[i])
                contours = section.simplify(1e-6).to_polygons()
                title = ("COUPE A-A","COUPE B-B")[i]
                x = 70+i*127
                if contours:
                    view(c,contours,(x,81),(94,47),title,118,True,(d,i),scales.get("xy"[i]),heading("xy"[i]))
                else:
                    label(c,x,77,"Hors matière")
                    heading("xy"[i])(x,118,title,94)
                end()
            begin('iso')
            heading("iso")(341,281,"VUE 3D",130)
            c.drawImage(image,275,198,132,77,preserveAspectRatio=True,anchor="c",mask=[255,255,255,255,255,255])
            end()
            c.setLineWidth(.35)
            begin('table')
            bend_table(c,d,rows[17*page:17*(page+1)])
            end()
            c.setLineWidth(.35)
            for key,(x,y,text,width) in captions.items():
                begin(key)
                dx,dy=(0,0) if layers else (offsets or {}).get("titles",{}).get(key,(0,0))
                label(c,x+dx,y+dy,text,3.6,width,"Helvetica-Bold")
                half=min(width,c.stringWidth(text,"Helvetica-Bold",3.6))/2
                c.setLineWidth(.18)
                c.line(x+dx-half,y+dy-2.1,x+dx+half,y+dy-2.1)
                end()
            c.rect(8,8,404,281)
            tools_block(c,d,stock)
            c.rect(342,34.5,70,9)
            label(c,344,39,"Plié par",3,16,"Helvetica-Bold",True)
            label(c,14,29,"TRAITS DE PLIAGE",3.2,90,"Helvetica-Bold",True)
            for i,(dash,name) in enumerate([([6,1,1,1],"Haut"),([2,1],"Bas")]):
                x = 14+i*46
                c.setStrokeColorRGB(*(UP if i==0 else DOWN))
                c.setDash(dash,0)
                c.line(x,22,x+24,22)
                c.setDash()
                c.setStrokeGray(0)
                label(c,x+27,22,name,3,18,left=True)
            cartouche(c,d,rep,ext,f"{page+1}/{pages}",(offsets or {}).get("revision","A"))
            c.showPage()
        c.save()
        target.replace(path)
