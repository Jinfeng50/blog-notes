"""Planar 2R, positive elbow branch, position task. Python 3 + NumPy.
Lengths in metres, angles in radians and times in seconds unless labelled.
Run without -O so that verification remains active. No hardware connections.
"""
from pathlib import Path
import json
import platform
import numpy as np

ROOT = Path(__file__).resolve().parent
L1 = L2 = 1.0
Q = np.deg2rad([[0., 90.], [90., 90.]])
T = 2.
norm = lambda x: np.linalg.norm(x, axis=-1)


def fk(q):
    a, b = np.asarray(q).T
    return np.stack((L1*np.cos(a)+L2*np.cos(a+b),
                     L1*np.sin(a)+L2*np.sin(a+b)), axis=-1)


def ik(p):
    x, y = p.T
    c = (x*x+y*y-L1**2-L2**2)/(2*L1*L2)
    if np.any(abs(c) > 1+1e-12):
        raise ValueError("outside workspace")
    b = np.arccos(np.clip(c, -1, 1))
    a = np.arctan2(y, x)-np.arctan2(L2*np.sin(b), L1+L2*np.cos(b))
    return np.column_stack((np.unwrap(a), b))


def paths(s):
    qj = Q[0]+s[:, None]*(Q[1]-Q[0])
    p0, p1 = fk(Q)
    target = p0+s[:, None]*(p1-p0)
    ql = ik(target)
    return qj, fk(qj), ql, fk(ql), target


def trapezoid(d, v, a):
    """Rest-to-rest symmetric profile, positive distance and limits."""
    peak = min(v, np.sqrt(d*a))
    ta = peak/a
    cruise = 0. if d <= v*v/a else (d-v*v/a)/v
    total = 2*ta+cruise
    assert abs(peak*(ta+cruise)-d) < 1e-12
    return dict(distance_m=d, limit_m_s=v, limit_m_s2=a, peak_m_s=peak,
                ramp_s=ta, cruise_s=cruise, total_s=total)


def s_curve(t):
    """Integrate a seven-phase jerk law exactly, right-continuous at switches."""
    x = np.zeros_like(t)
    v, a, j = x.copy(), x.copy(), x.copy()
    # Changes to jerk at the eight boundaries.
    for start, step in zip([0,.25,.5,.75,1.5,1.75,2,2.25], [1,-1,-1,1,-1,1,1,-1]):
        h = np.maximum(0., t-start)
        k = step*1.6
        x += k*h**3/6
        v += k*h**2/2
        a += k*h
        j += k*(t >= start)
    return x, v, a, j


def main():
    if not __debug__:
        raise RuntimeError("Run without -O")
    t = np.linspace(0, T, 2001)
    qj, pj, ql, pl, target = paths(t/T)
    mid = len(t)//2
    close = lambda x,y: np.testing.assert_allclose(x,y,atol=1e-12,rtol=0.)
    close(Q, [[0,np.pi/2],[np.pi/2,np.pi/2]])
    close(fk(Q), [[1,1],[-1,1]])
    close(ik(pj),qj)
    close(pl,target)
    close(np.rad2deg(ql[mid]), [30,120])
    close(np.rad2deg(qj[mid]), [45,90])
    x = 1-t
    db = x/np.sin(ql[:,1])
    vl = np.column_stack((1/(1+x*x)-db/2, db))
    vj = np.tile((Q[1]-Q[0])/T,(len(t),1))
    out = dict(python=platform.python_version(), numpy=np.__version__, length_m=[L1,L2],
               duration_s=T, samples=len(t), max_fk_ik_error_m=norm(pl-target).max(),
               endpoints_m=fk(Q).tolist(), time_law='s=t/T (nonzero endpoint velocities)')
    for key, q, p, v, exact, offset in [
        ('MoveJ',qj,pj,vj,np.pi/np.sqrt(2),np.sqrt(2)-1),
        ('MoveL',ql,pl,vl,2.,0.)]:
        close(q[[0,-1]],Q)
        assert np.max(abs(np.diff(q,axis=0))) < .002
        length = norm(np.diff(p,axis=0)).sum()
        # Projection onto the finite segment from (1,1) to (-1,1).
        foot = np.column_stack((np.clip(p[:,0],-1,1),np.ones(len(t))))
        error = norm(p-foot).max()
        assert abs(length-exact)<1e-7 and abs(error-offset)<1e-12
        diff = abs(np.gradient(q,t,axis=0,edge_order=2)-v).max()
        assert diff < 2e-6
        a,b = q.T
        da,db = v.T
        speed = np.column_stack((-np.sin(a)*da-np.sin(a+b)*(da+db),
                                  np.cos(a)*da+np.cos(a+b)*(da+db)))
        close(norm(speed),np.full(len(t),exact/T))
        if key=='MoveL':
            close(speed,np.tile([-1.,0.],(len(t),1)))
        out[key] = dict(length_m=length, analytic_m=exact, deviation_m=error,
                        midpoint_deg=np.rad2deg(q[mid]).tolist(),
                        velocity_start_mid_end_rad_s=v[[0,mid,-1]].tolist(),
                        peak_abs_rad_s=abs(v).max(axis=0).tolist(),
                        max_difference_rad_s=diff)
    assert np.max(qj[:,1]) < np.deg2rad(110) < ql[mid,1]
    out['profiles']=[trapezoid(*args) for args in [
        (.3,.2,.4),(.04,.2,.4),(.3,.4,.4),(.3,.2,.8),(.1,.2,.4)]]
    z,u,w,j = s_curve(np.linspace(0,2.25,2251))
    close([z[-1],u[-1],w[-1],abs(u).max(),abs(w).max(),abs(j).max()],
          [.3,0,0,.2,.4,1.6])
    out['s_curve'] = dict(end_m=z[-1],duration_s=2.25,jerk_limit_m_s3=1.6)
    out['corner'] = [dict(radius_m=r,offset_m=r*(np.sqrt(2)-1),
                     speed_bound_m_s=np.sqrt(2*r),normal_at_0_2_m_s2=.2**2/r)
                     for r in (.005,.02)]
    out['checks']='passed'
    data = np.column_stack([t,t/T,qj,pj,vj,ql,pl,vl])
    header = 't_s,s,'+','.join(k+'_'+c for k in ('J','L') for c in
        ('q1_rad','q2_rad','x_m','y_m','dq1_rad_s','dq2_rad_s'))
    np.savetxt(ROOT/'results.csv',data,delimiter=',',header=header,comments='',fmt='%.13g')
    text = json.dumps(out,indent=2,allow_nan=False)
    (ROOT/'verification.json').write_text(text+'\n')
    print(text)


if __name__ == '__main__':
    main()
