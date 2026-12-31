"""Aspect brut en coordonnées du flan, indépendant de la pose et de la caméra."""
import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk


def install(actor):
    mapper=actor.GetMapper()
    mapper.MapDataArrayToVertexAttribute("stockPosition","stock_mm",0,-1)
    shader=actor.GetShaderProperty()
    shader.AddVertexShaderReplacement("//VTK::PositionVC::Dec",True,
        "//VTK::PositionVC::Dec\nin vec3 stockPosition; out vec3 stockMM;\n",False)
    shader.AddVertexShaderReplacement("//VTK::PositionVC::Impl",True,
        "//VTK::PositionVC::Impl\n stockMM=stockPosition;\n",False)
    shader.AddFragmentShaderReplacement("//VTK::Light::Dec",True,"""
        //VTK::Light::Dec
        in vec3 stockMM;
        float grainHash(vec2 p) {
            vec3 q=fract(p.xyx*vec3(.1031,.1030,.0973));
            q+=dot(q,q.yzx+33.33);
            return fract((q.x+q.y)*q.z);
        }
        float grain(vec2 p) {
            vec2 i=floor(p), u=fract(p);
            u=u*u*(3.-2.*u);
            return mix(mix(grainHash(i),grainHash(i+vec2(1,0)),u.x),
                       mix(grainHash(i+vec2(0,1)),grainHash(i+vec2(1,1)),u.x),u.y)-.5;
        }
    """,False)
    shader.AddFragmentShaderReplacement("//VTK::Light::Impl",True,"""
        //VTK::Light::Impl
        vec3 nStock=normalize(cross(dFdx(stockMM),dFdy(stockMM)));
        vec2 uv=stockMM.xy;
        float pixel=max(length(dFdx(uv)),length(dFdy(uv)));
        vec3 eyeRay=normalize(vertexVCVSOutput.xyz);
        vec3 N=normalize(normalVCVSOutput);
        vec3 R=reflect(eyeRay,N);
        float band=R.y+.28*R.x;
        float rim=pow(1.-clamp(abs(dot(eyeRay,N)),0.,1.),3.);
        bool steel=metalFamily==1;
        bool inox=metalFamily==2;
        bool alu=metalFamily==3;
        float gloss=steel?.16:(inox?.54:.27);
        float width=inox?.17:(steel?.32:.43);
        vec3 base=gl_FragData[0].rgb;
        if (abs(nStock.z)<.65) {
            // Stries dans l'épaisseur, y compris dans les perçages.
            vec2 path=uv+vec2(.008,.012)*stockMM.z*stockMM.z;
            float lines=.74*grain(path*6.2)*(1.-smoothstep(.11,.42,pixel))
                       +.31*grain(path*14.)*(1.-smoothstep(.035,.13,pixel));
            band+=.40*lines;
            vec3 cut=steel?vec3(.24,.23,.22):(inox?vec3(.69,.71,.72):vec3(.93,.94,.95));
            base=cut*(.48+.59*abs(N.z*.45+N.y*.76+N.x*.38)+.58*lines);
            if(inox) base*=mix(vec3(1.),vec3(1.05,.92,.79),smoothstep(.84,1.,stockMM.z/sheetHeight));
            gloss=steel?.21:(inox?.68:.34);
        } else {
            float scale=grain(uv*vec2(.042,.083))+.55*grain(uv*.35)*(1.-smoothstep(1.,4.,pixel));
            float rolled=grain(uv*vec2(.052,2.1))*(1.-smoothstep(.18,.7,pixel));
            base*=1.+scale*(steel?.24:.065)+rolled*(steel?.11:.055);
            band+=scale*.037+rolled*.016;
        }
        float panel=1.-smoothstep(.03,width,abs(band-.4));
        float strip=1.-smoothstep(.01,width*.58,abs(band+.38));
        vec3 glint=vec3(.86,.94,1.)*(panel+.74*rim)+vec3(1.,.94,.84)*strip;
        if (steel) glint=vec3(.70,.90,1.19)*(panel+.74*rim+strip);
        // Les cellules de contact sont rouges ou orange. Garder la finition
        // sur les autres faces, même pendant une alerte.
        bool contact=collisionPaint!=0 && gl_FragData[0].r>gl_FragData[0].b+.05;
        if (metalFamily>0 && !contact)
            gl_FragData[0].rgb=mix(base,vec3(1.),min(glint*gloss,vec3(.78)));
    """,False)
    uniforms=shader.GetFragmentCustomUniforms()
    uniforms.SetUniformi("metalFamily",0)
    uniforms.SetUniformf("sheetHeight",1.)
    uniforms.SetUniformi("collisionPaint",0)
    return uniforms


def bind(mesh,actor,flat,material):
    coords=np.array(flat,dtype=np.float32,copy=True)
    coords[:,2]-=coords[:,2].min()
    data=numpy_to_vtk(coords,deep=True)
    data.SetName("stock_mm")
    mesh.GetPointData().AddArray(data)
    u=actor.GetShaderProperty().GetFragmentCustomUniforms()
    u.SetUniformf("sheetHeight",max(float(coords[:,2].max()),.001))
    tint(actor,material)


def tint(actor,material):
    family={"Acier":1,"Inox":2,"Aluminium":3}.get(material.partition(" ")[0],0)
    actor.GetShaderProperty().GetFragmentCustomUniforms().SetUniformi("metalFamily",family)
    actor.GetProperty().SetColor(((.91,.94,1.),(.32,.355,.39),(.65,.69,.73),(.82,.84,.85))[family])
