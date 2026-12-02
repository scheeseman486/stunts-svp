"""Simplify the original planar cloud silhouette and shaded underside."""
import copy,math
from collections import Counter
from convert_models import triangulate

def boundary(model,material=None):
    edges=Counter((a,b)for f in model['faces']if material is None or f['material']==material
                  for a,b in zip(f['vertices'],f['vertices'][1:]+f['vertices'][:1]))
    outer=[(a,b)for a,b in edges if (b,a)not in edges]
    assert all(n==1 for n in edges.values())
    nexts=dict(outer);assert len(nexts)==len(outer)
    start=min(nexts);result=[start];at=nexts[start]
    while at!=start:
        assert at not in result;result.append(at);at=nexts[at]
    assert len(result)==len(outer)
    return result

def area(indices,vertices):
    return sum(vertices[a][0]*vertices[b][1]-vertices[b][0]*vertices[a][1]
               for a,b in zip(indices,indices[1:]+indices[:1]))

def simplify(indices,vertices,tolerance,minimum):
    result=list(indices);original=area(result,vertices)
    # Keep all four extent landmarks, so small clouds retain their width,
    # height and principal puff even at the cheaper setting.
    protected={min(result,key=lambda i:vertices[i][axis])for axis in [0,1]}
    protected|={max(result,key=lambda i:vertices[i][axis])for axis in [0,1]}
    def cross(a,b,c):return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
    def intersects(a,b,c,d):
        return cross(a,b,c)*cross(a,b,d)<0 and cross(c,d,a)*cross(c,d,b)<0
    while len(result)>minimum:
        candidates=[]
        for j,i in enumerate(result):
            if i in protected:continue
            a,p,b=[vertices[result[k%len(result)]]for k in [j-1,j,j+1]]
            dx,dy=b[0]-a[0],b[1]-a[1];length=dx*dx+dy*dy
            t=max(0,min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/length))if length else 0
            error=math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy)
            candidates.append((error,j,i))
        if not candidates:break
        error,j,i=min(candidates)
        if error>tolerance:break
        candidate=result[:j]+result[j+1:];newarea=area(candidate,vertices)
        a,b=vertices[result[j-1]],vertices[result[(j+1)%len(result)]]
        crossing=any(intersects(a,b,vertices[c],vertices[d])for c,d in zip(result,result[1:]+result[:1])
                     if c not in [result[j-1],i,result[(j+1)%len(result)]]and d not in [result[j-1],i,result[(j+1)%len(result)]])
        if crossing or newarea*original<=0 or not .65<=abs(newarea/original)<=1.35:
            protected.add(i);continue
        result=candidate
    return result

def decimate(model,quality):
    assert quality in ['balanced','fast']
    tolerance=32 if quality=='balanced'else 64
    original_faces=len(model['faces']);original_vertices=len(model['vertices'])
    material={f['material']:f for f in model['faces']};assert set(material)=={96,97}
    # Paint the complete silhouette white before shading the underside. This
    # prevents simplification of the shared seam from leaving transparent gaps.
    outlines=[boundary(model),boundary(model,97)]
    reduced=[simplify(p,model['vertices'],tolerance,5 if i==0 else 4)for i,p in enumerate(outlines)]
    if quality=='fast':
        white=reduced[0];v=model['vertices']
        turns=[(v[white[(i+1)%len(white)]][0]-v[white[i]][0])*(v[white[(i+2)%len(white)]][1]-v[white[(i+1)%len(white)]][1])
               -(v[white[(i+1)%len(white)]][1]-v[white[i]][1])*(v[white[(i+2)%len(white)]][0]-v[white[(i+1)%len(white)]][0])for i in range(len(white))]
        wedge=[min(white,key=lambda i:v[i][0]),max(white,key=lambda i:v[i][0]),min(white,key=lambda i:v[i][1])]
        if len(set(wedge))==3 and area(wedge,v)!=0 and (all(x>=0 for x in turns)or all(x<=0 for x in turns)):
            if area(wedge,v)*area(white,v)<0:wedge.reverse()
            reduced[1]=wedge

    faces=[]
    for group,(indices,mat)in enumerate(zip(reduced,[96,97])):
        for triangle in triangulate(indices,model['vertices']):
            f=copy.deepcopy(material[mat]);f.update(vertices=triangle,depth_vertex=triangle[0],
                source_primitive=group,anchor_primitive=group,queue_tag=group*257)
            faces.append(f)
    model['faces']=faces
    model['cloud_decimation']=dict(quality=quality,tolerance_model_units=tolerance,
        local_removal_screen_threshold_pixels=tolerance*168/3750,original_faces=original_faces,
        original_vertices=original_vertices,original_outlines=outlines,reduced_outlines=reduced,
        full_white_silhouette_under_gray=True,gray_style='lower wedge'if quality=='fast'and len(reduced[1])==3 else'simplified original strip')
    return model
