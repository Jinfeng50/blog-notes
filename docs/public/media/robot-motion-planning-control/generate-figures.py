"""Generate article SVGs and animated GIF. Run numerical-example.py first.
Requires NumPy, Matplotlib, Pillow and Noto Sans CJK. No controller connection.
"""
from pathlib import Path
import runpy
import heapq
import numpy as np
from PIL import Image
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Circle
from matplotlib.lines import Line2D

root = Path(__file__).resolve().parent
assets = root/'assets'
assets.mkdir(exist_ok=True)
model = runpy.run_path(str(root/'numerical-example.py'))
fk, paths, scurve = [model[k] for k in ('fk','paths','s_curve')]
T = model['T']
data = np.loadtxt(root/'results.csv', delimiter=',', skiprows=1)
t, s = data[:,:2].T
qj,pj,vj,ql,pl,vl = np.split(data[:,2:],6,axis=1)
blue,orange,green,ink,muted,grid,red = '#2356b6','#b64c0c','#007868','#152e49','#516883','#d9e3ed','#b42441'
mpl.rcParams.update({'font.family':'Noto Sans CJK JP','svg.fonttype':'path',
    'svg.hashsalt':'robot2R','axes.spines.top':False,'axes.spines.right':False,
    'font.size':13,'axes.titlesize':15,'axes.titlepad':11,'axes.labelcolor':ink,
    'text.color':ink,'axes.edgecolor':muted,'xtick.color':muted,'ytick.color':muted,
    'xtick.labelsize':11,'ytick.labelsize':11,'axes.grid':True,'grid.color':grid,
    'axes.axisbelow':True,'lines.linewidth':2.6,'legend.frameon':False,
    'figure.facecolor':'white','savefig.facecolor':'white'})


def save(f,name):
    f.savefig(assets/(name+'.svg'),bbox_inches='tight',pad_inches=.2,metadata={'Date':None,'Title':name})
    plt.close(f)


def axes(a,x,y,title='',equal=False):
    a.set(xlabel=x,ylabel=y,title=title)
    if equal:
        a.set_aspect('equal',adjustable='box')


def key(f,names,colors,styles=None):
    f.legend([Line2D([],[],c=c,ls=l) for c,l in zip(colors,styles or ['-']*len(colors))],
             names,ncol=len(names),loc='lower center',bbox_to_anchor=(.5,-.02))


def arm(a,q,c,alpha=1):
    e = np.array([np.cos(q[0]),np.sin(q[0])])
    return a.plot(*np.array([[0,0],e,fk(q)]).T,'o-',c=c,alpha=alpha,lw=3,
                  markersize=7,markeredgecolor='white')[0]


def arrow(a,p,q,color=ink):
    a.annotate('',q,p,arrowprops=dict(arrowstyle='-|>',lw=1.8,color=color,mutation_scale=16))


def arms(animated=False):
    f,A=plt.subplots(1,2,figsize=(10,4.35),dpi=90)
    f.subplots_adjust(left=.085,right=.98,wspace=.27,bottom=.18,top=.81)
    lines=[]
    for a,q,p,c,title in zip(A,[qj,ql],[pj,pl],[blue,orange],['MoveJ','MoveL']):
        axes(a,'x (m)','y (m)',title,True)
        a.set(xlim=(-1.28,1.28),ylim=(-.15,1.72),xticks=[-1,-.5,0,.5,1],yticks=[0,.5,1,1.5])
        a.plot(*p.T,c=c,lw=3.5)
        for k,name in [(0,'A'),(-1,'B')]:
            a.text(p[k,0],1.13,name,color=c,ha='center')
            a.scatter(*p[k],color=c,s=45,zorder=3)
        if not animated:
            for i in [0,500,1500,2000]:
                arm(a,q[i],muted,.25)
            arrow(a,p[1240],p[1340],c)
        lines.append(arm(a,q[1000],ink))
    if not animated:
        save(f,'movej-vs-movel')
        return
    stamp=f.text(.5,.94,'',ha='center',color=muted)
    frames=[]
    for i in range(0,len(t),25):
        for line,q in zip(lines,[qj[i],ql[i]]):
            line.set_data([0,np.cos(q[0]),fk(q)[0]],[0,np.sin(q[0]),fk(q)[1]])
        stamp.set_text(f't = {t[i]:.3f} s     |     s = {s[i]:.3f}')
        f.canvas.draw()
        frames.append(Image.fromarray(np.asarray(f.canvas.buffer_rgba())[:,:,:3].copy()).quantize(128))
    frames[0].save(assets/'two-link.gif',save_all=True,append_images=frames[1:],
                   duration=[50]*80+[950],loop=0,disposal=2)
    plt.close(f)


def joint_plot():
    f,A=plt.subplots(2,2,figsize=(10,6.65))
    f.subplots_adjust(hspace=.54,wspace=.32,bottom=.17)
    for (q,p,v,c) in [(qj,pj,vj,blue),(ql,pl,vl,orange)]:
        A[0,0].plot(*p.T,c=c)
        A[0,1].plot(*np.rad2deg(q).T,c=c)
        for a,b in zip(A[1],v.T):
            a.plot(t,b,c=c)
        for a,b in zip(A[0],[p,np.rad2deg(q)]):
            a.scatter(*b[1000],color=c,zorder=3)
    axes(A[0,0],'x (m)','y (m)','TCP 位置')
    axes(A[0,1],'q1 (°)','q2 (°)','关节配置')
    for i,a in enumerate(A[1]):
        axes(a,'t (s)','rad/s',['肩关节角速度','肘关节角速度'][i])
        a.set_ylim(-1.15,1.25)
    key(f,['MoveJ','MoveL'],[blue,orange])
    save(f,'joint-vs-cartesian')


def corner(r):
    h=np.linspace(-np.pi/2,0,100)
    return np.r_[-35,-r+r*np.cos(h),0],np.r_[0,r+r*np.sin(h),35]


def geometry():
    f,A=plt.subplots(1,3,figsize=(11,4.1))
    f.subplots_adjust(wspace=.43)
    theta=np.linspace(0,np.pi/2,100)
    for i,(a,title,c) in enumerate(zip(A,['MoveL × 2','MoveP','MoveC'],[orange,green,blue])):
        axes(a,'x (mm)','y (mm)',title,True)
        a.set(xlim=(-40,6),ylim=(-5,41),xticks=[-35,-20,0],yticks=[0,20,35])
        if i<2:
            a.plot(*corner(0),'--',color=muted,lw=1)
            a.plot(*corner(15*i),color=c)
            a.scatter(0,0,c=ink,marker='x',s=75,zorder=4)
            a.text(2,2,'W',ha='left')
            arrow(a,(-33,0),(-24,0),c)
        else:
            a.plot(-35+35*np.sin(theta),35-35*np.cos(theta),c=c)
            a.scatter(-35+35/np.sqrt(2),35-35/np.sqrt(2),color=ink,zorder=4)
            a.text(-14,14,'V',ha='right')
            arrow(a,(-6.68,14.43),(-3.82,19.1),c)
        for x,y,n in [(-35,0,'A'),(0,35,'B')]:
            a.scatter(x,y,c=c,zorder=4)
            a.text(x-3 if y else x,y-2 if y else 4,n,ha='right' if y else 'center')
    save(f,'motion-primitives')
    f,A=plt.subplots(1,2,figsize=(10,4.8))
    f.subplots_adjust(wspace=.35,bottom=.2)
    for a in A:
        for r,c,l in [(0,muted,'--'),(20,blue,'-'),(5,orange,'-')]:
            a.plot(*corner(r),color=c,ls=l)
        a.scatter(0,0,marker='x',color=ink,zorder=4,s=80)
        a.text(1.6,-2 if a is A[0] else -1,'W')
        axes(a,'x (mm)','y (mm)','',True)
    A[0].set(xlim=(-38,6),ylim=(-5,39),title='相切圆弧模型')
    A[1].set(xlim=(-12,3),ylim=(-3,12),title='转角局部放大')
    arrow(A[1],(0,0),(-5.858,5.858))
    A[1].text(-7,1.4,'8.28 mm',color=blue,ha='center')
    key(f,['原折线','r = 5 mm','r = 20 mm'],[muted,orange,blue],['--','-','-'])
    save(f,'blend-radius')


def timing():
    f,a=plt.subplots(figsize=(9,3.8))
    f.subplots_adjust(bottom=.25)
    for d,c in [(.04,orange),(.3,blue)]:
        row=model['trapezoid'](d,.2,.4)
        h,v,m=row['ramp_s'],row['peak_m_s'],row['total_s']
        a.plot([0,h,m-h,m],[0,v,v,0],color=c,ls='--' if c==orange else '-',zorder=4 if c==orange else 2)
    u=np.linspace(0,2.25,901)
    a.plot(u,scurve(u)[1],c=green,ls='-.')
    axes(a,'t (s)','v (m/s)')
    key(f,['三角形 · 40 mm','梯形 · 300 mm','S 曲线 · 300 mm'],[orange,blue,green],['--','-','-.'])
    save(f,'velocity-profiles')
    f,A=plt.subplots(2,2,figsize=(10,6))
    f.subplots_adjust(hspace=.42,wspace=.32,bottom=.17)
    h=u/2.25
    three=[3*h**2-2*h**3,6*h-6*h*h,6-12*h,-12+0*h]
    five=[10*h**3-15*h**4+6*h**5,30*h**2*(1-h)**2,60*h-180*h**2+120*h**3,60-360*h+360*h**2]
    for i,(a,b,c,d,y) in enumerate(zip(A.flat,three,five,scurve(u),['x (m)','v (m/s)','a (m/s²)','jerk (m/s³)'])):
        a.plot(u,.3*b/2.25**i,c=orange,ls='--')
        a.plot(u,.3*c/2.25**i,c=blue)
        a.plot(u,d,c=green,ls='-.',drawstyle='steps-post' if i==3 else 'default')
        axes(a,'t (s)',y)
    key(f,['三次','五次','分段恒定 jerk'],[orange,blue,green],['--','-','-.'])
    save(f,'trajectory-derivatives')


def tracking():
    f,A=plt.subplots(1,2,figsize=(10,3.75))
    f.subplots_adjust(wspace=.34,bottom=.25)
    u=t/T
    ref=10*u**3-15*u**4+6*u**5
    actual=np.zeros_like(t)
    for i in range(1,len(t)):
        actual[i]=actual[i-1]+.001/.08*(ref[i-1]-actual[i-1])
    A[0].plot(t,ref,c=blue)
    A[0].plot(t,actual,c=orange,ls='--')
    A[1].plot(t,ref-actual,c=green)
    axes(A[0],'t (s)','q (rad)','单关节一阶模型')
    axes(A[1],'t (s)','e (rad)','参考减反馈')
    key(f,['参考','模拟反馈','跟踪误差'],[blue,orange,green],['-','--','-'])
    print('peak simulated error (rad)',max(ref-actual))
    save(f,'trajectory-tracking')


def collision():
    # Tabletop example. Zero-width links, circle obstacle, margins in metres.
    center=np.array([.50,1.14])
    r=.18
    def distance(q):
        elbow=np.stack([np.cos(q[:,0]),np.sin(q[:,0])],axis=1)
        def segment(a,b):
            d=b-a
            h=np.clip(((center-a)*d).sum(axis=1)/(d*d).sum(axis=1),0,1)
            return model['norm'](a+h[:,None]*d-center)
        return np.minimum(segment(0,elbow),segment(elbow,fk(q)))-r
    def edge(a,b):
        return np.linspace(a,b,1+max(2,int(np.ceil(max(abs(a-b))/.005))))
    def ok(q):
        return distance(q).min()>.025
    rng=np.random.default_rng(42)
    nodes=np.vstack([qj[[0,-1]],np.deg2rad(rng.uniform([-20,50],[100,150],(400,2)))])
    nodes=nodes[distance(nodes)>.025]
    costs={0:0}
    queue=[(0.,0,[0])]
    while queue:
        cost,i,path=heapq.heappop(queue)
        if i==1:
            break
        if cost>costs[i]:
            continue
        d=model['norm'](nodes-nodes[i])
        for k in np.argsort(d)[1:19]:
            score=cost+d[k]
            if score<costs.get(k,np.inf) and ok(edge(nodes[i],nodes[k])):
                costs[k]=score
                heapq.heappush(queue,(score,k,path+[k]))
    assert path[-1]==1
    raw=nodes[path]
    short=[raw[0]]
    i=0
    while i<len(raw)-1:
        i=next(k for k in range(len(raw)-1,i,-1) if ok(edge(raw[i],raw[k])))
        short.append(raw[i])
    smooth=np.array(short)
    for _ in range(4):
        a,b=smooth[:-1],smooth[1:]
        smooth=np.vstack([smooth[0],np.stack([.75*a+.25*b,.25*a+.75*b],axis=1).reshape(-1,2),smooth[-1]])
    dense=lambda points:np.vstack([edge(a,b) for a,b in zip(points,points[1:])])
    print('PRM',len(nodes),'path nodes',len(raw),'shortcut',len(short))
    print('sampled clearances (m)',[float(distance(q).min()) for q in (qj,ql,dense(raw),dense(smooth))])
    assert ok(dense(smooth)) and all(distance(q).min()<0 for q in (qj,ql))
    f,A=plt.subplots(1,2,figsize=(11,4.6))
    f.subplots_adjust(left=.08,right=.985,wspace=.31,bottom=.22)
    for a in A:
        axes(a,'x (m)','y (m)','',True)
        a.set(xlim=(-1.23,1.23),ylim=(-.14,1.65))
        a.add_patch(Circle(center,r,color=red,alpha=.72,zorder=4))
        a.text(-1.1,1.13,'B')
        a.text(1.02,1.13,'A')
    A[0].set_title('直接插值')
    A[0].plot(*pj.T,color=blue)
    A[0].plot(*pl.T,color=orange)
    idx=np.where((distance(qj)<0)&(model['norm'](pj-center)>r+.12))[0]
    arm(A[0],qj[idx[len(idx)//2]],ink)
    A[1].set_title('关节空间规划后映射到 TCP')
    A[1].plot(*fk(dense(raw)).T,'--',color=muted)
    A[1].scatter(*fk(raw).T,color=muted,s=22)
    safe=dense(smooth)
    A[1].plot(*fk(safe).T,color=green)
    arm(A[1],safe[len(safe)//2],ink)
    key(f,['MoveJ','MoveL','采样路径','简化与平滑','障碍物'],[blue,orange,muted,green,red],['-','-','--','-','-'])
    save(f,'collision-planning')


def chart(name,rows,connections):
    f,a=plt.subplots(figsize=(11,1.35*len(rows)))
    a.set(xlim=(0,12),ylim=(3*len(rows),0))
    a.axis('off')
    for i,row in enumerate(rows):
        for j,(label,sub) in enumerate(row):
            x,y=4*j+2,3*i+1.5
            c=[blue,green,orange,blue][i]
            a.add_patch(FancyBboxPatch((x-1.72,y-1),3.44,2,boxstyle='round,pad=0.03,rounding_size=0.17',
                                      fc=c+'0c',ec=c,lw=1.4))
            a.text(x,y-.32,label,ha='center',va='center',fontsize=14,color=c,weight='bold')
            a.text(x,y+.41,sub,ha='center',va='center',fontsize=11.6)
    for i,j in connections:
        p,q=[np.array([2+4*(n%3),1.5+3*(n//3)]) for n in (i,j)]
        d=np.sign(q-p)*[1.74,1.04]
        arrow(a,p+d,q-d,green if j<i else ink)
    if name=='motion-pipeline':
        a.plot([10,10,.03,.03],[8.52,9.55,9.55,4.5],c=green,ls='--',lw=1.6,clip_on=False)
        arrow(a,(.03,4.5),(.30,4.5),green)
        a.text(5,9.37,'关节位置与估计速度反馈',color=green,ha='center',fontsize=12,clip_on=False)
    if name=='action-execution':
        a.plot([2,10],[6,6],c=green,lw=1.6)
        for x in [2,6,10]:
            a.plot([x,x],[5.53,6],c=green,lw=1.6)
        arrow(a,(2,6),(2,6.53),green)
    save(f,name)


chart('motion-pipeline',[
    [('任务与目标','抓取位姿、工艺要求'),('生成路径','关节或工具空间'),('运动学与约束','选支、限位、碰撞')],
    [('关节控制器','参考与反馈比较'),('插补与采样','每周期的关节参考'),('时间参数化','速度、加速度等约束')],
    [('驱动与执行器','电流、电机、传动'),('机械臂','关节与负载'),('传感器','编码器、力传感器')]],
    [(0,1),(1,2),(2,5),(5,4),(4,3),(3,6),(6,7),(7,8)])
chart('software-stack',[
    [('模型与状态','URDF、SRDF、关节状态'),('MoveIt 2','PlanningScene 与请求'),('规划插件','OMPL 或 Pilz 等')],
    [('控制器与驱动','ros2_control、硬件接口'),('轨迹执行','FollowJointTrajectory'),('轨迹后处理','按需定时、平滑与复查')]],
    [(0,1),(1,2),(2,5),(5,4),(4,3)])
chart('action-execution',[
    [('关节位置序列','反归一化、对齐关节'),('末端增量','参考系、基准时刻'),('抓取目标','物体位姿与抓取偏置')],
    [('按时间拼接','重采样、检查交界'),('合成位姿','连续 IK 或局部跟踪'),('技能与路径规划','接近、夹取、抬升')],
    [('约束检查','限速、碰撞、时效'),('跟踪与执行','控制器、驱动器'),('观察结果','反馈、重估与重规划')]],
    [(0,3),(1,4),(2,5),(6,7),(7,8)])
arms()
arms(True)
joint_plot()
geometry()
timing()
tracking()
collision()
