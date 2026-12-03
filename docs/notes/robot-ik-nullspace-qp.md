---
title: 机器人逆运动学：多解、冗余、奇异位形与 QP 求解
summary: 从七自由度机械臂的小目标、大关节运动出发，用二连杆算例解释 IK 多解、零空间与奇异，再把一轮带关节约束的运动求解写成 QP。
tags:
  - 机器人
  - 运动学
  - 优化
date: 2026-12-03
comments: true
---

# 机器人逆运动学：多解、冗余、奇异位形与 QP 求解

一台七自由度机械臂正在跟踪夹爪的位姿目标。操作员把目标挪了一点，某些关节却大幅转动；另一次，夹爪几乎停在原地，肘部仍在调整。

**这是教学用的假设场景，不是真机实验记录。**只凭这两种现象，还不能诊断为“遇到奇点”。求解器可能换了解，也可能在调整冗余姿态；如果异常发生在使能瞬间，还要检查初始目标是否与实测状态一致。

先把同一周期的末端目标、求解出的关节指令、实际关节反馈放在一起看。指令已经跳变，就追查求解与接口；指令平滑而实测异常，则要往伺服跟踪、状态估计和执行器方向查。接下来从末端目标跟到关节指令，看看运动在哪一步被放大。

## 目标位姿只是起点

设固定基座机械臂有 $n$ 个旋转关节，关节向量 $q\in\mathbb R^n$，单位 rad。正运动学（FK）根据模型计算末端相对基座的位姿：

$$
T(q)=\begin{bmatrix}R(q)&p(q)\\0&1\end{bmatrix}.
$$

其中 $p\in\mathbb R^3$ 是位置，单位 m；$R\in SO(3)$ 是旋转矩阵。逆运动学（IK）则给定目标 $T_d$，寻找满足所选任务与约束的 $q$。有时只要求位置，有时还要求朝向，问题并不相同。

解析方法利用机构几何与代数关系求解，能否得到方便的闭式表达取决于机构。数值方法从一个初值出发，反复计算误差并更新关节。数值解可以达到很小的残差；解析公式也会遇到浮点误差、限位过滤与分支选择。[Modern Robotics 第 6.2 节][mr-ik]用 Newton–Raphson 说明了初值和局部线性化怎样影响迭代。

评价一次求解，要分开看：

| 要问的事 | 实际检查什么 |
| --- | --- |
| 怎样求的？ | 解析、迭代求根、数值优化等方法 |
| 算得准吗？ | 平移与旋转残差是否各自满足容差 |
| 解能用吗？ | 是否满足关节范围及已建模的碰撞等约束 |
| 解足够好吗？ | 对指定代价，是否只是可行解、局部最优，或有全局最优保证 |

“次优”也需要明确代价与比较对象。低残差并不证明关节可行，求解器报告收敛也不自动证明全局最优。

IK 找到终点关节配置以后，轨迹规划还要决定从当前状态怎样走过去，包括中途碰撞、路径约束和时间参数。底层伺服根据反馈跟踪位置、速度或力矩指令。两端都不碰撞，连接它们的运动仍可能穿过桌面。逐周期做 differential IK 可以生成局部运动，但不能据此宣称已经解决全局路径规划。[MoveIt 运动规划说明][planning]

## 同一个位置，为什么能有不同的关节解

先看一台更容易画清楚的平面二连杆机械臂。两杆长度为 $l_1,l_2$，$q_1$ 从基座 x 轴逆时针量起，$q_2$ 是第二杆相对第一杆的转角：

$$
x=l_1\cos q_1+l_2\cos(q_1+q_2),\qquad
 y=l_1\sin q_1+l_2\sin(q_1+q_2).
$$

只给定末端位置 $(x,y)$ 时，

$$
\cos q_2=\frac{x^2+y^2-l_1^2-l_2^2}{2l_1l_2},\qquad
q_2=\pm\arccos(\cdot).
$$

当右侧落在 $(-1,1)$，且关节范围允许时，通常存在两支解。令两杆各长 1 m、目标为 $(1,1)$ m，就得到 $(q_1,q_2)=(0°,90°)$ 和 $(90°,-90°)$：肘在目标连线两侧，末端位置相同。

![二连杆到达同一位置的 elbow-down 和 elbow-up 两支解](/media/robot-ik-nullspace-qp/assets/two-branches.svg)

两支的末端朝向不同。这里故意只解二维位置任务，不能把它当作同一完整位姿的两解，更不能拿它演示七自由度冗余。

回到七自由度机械臂：完整位姿任务在通常位形下提供六个独立的局部约束，仍可能留下一族连续变化的关节配置。与二连杆两支离散解相比，这种冗余让肘部有机会在末端不动时调整。限位、障碍或额外任务会缩小可用的运动范围。

数值 IK 若每周期都从同一个默认姿态启动，可能反复找到离当前状态很远的解。用上一周期解或当前实测关节作初值，并加入姿态偏好，有助于连续选解；执行滞后明显时，不能只沿着旧指令继续积分。即便用了热启动，目标越过可达边界、约束开始起作用，仍可能导致求解失败或明显改变运动方向。

还要排除角度表示造成的假跳变。$179°\rightarrow-179°$ 的原始差值是 $-358°$，模 $360°$ 的最短角差却是 $+2°$。对允许连续旋转的关节，应结合编码器累计圈数与接口约定做角度展开。若关节硬限位是 $[-180°,180°]$，短路跨过 $180°$ 并不合法；走区间内部的长路是否可行，又要检查路径。不能对所有关节统一取模。真正的分支切换要结合连续关节轨迹、FK 和机构姿态判断。

## 肘在动，末端为什么可以不动

在二连杆中，单独转肩会带着整条手臂扫动，单独转肘只改变第二杆的贡献。两种瞬时末端速度相加，就是总速度。Jacobian（雅可比矩阵）的每一列，记录一个关节以单位速度运动时对任务速度的贡献。[Modern Robotics 第 5 章][mr-jac]

对三维机械臂，本文使用基座坐标系表达的几何速度，排列为先线速度、后角速度：

$$
v=\begin{bmatrix}\dot p\\\omega\end{bmatrix}
=J(q)\dot q,\qquad J\in\mathbb R^{6\times n}.
$$

$\dot q$ 单位 rad/s，$\dot p$ 单位 m/s，$\omega$ 单位 rad/s；$J$ 上三行的单位为 m/rad，下三行为 rad/rad。$\omega$ 满足 $\dot R=[\omega]_\times R$，不是欧拉角逐项求导。只跟踪三维位置时，取位置 Jacobian，行数变成 3。教材里的空间 twist 常按 $[\omega;v_s]$ 排列，且 $v_s=\dot p-\omega\times p$；接库时要转换定义，不能直接拼接。

若某个关节速度向量满足 $J\dot q_0=0$，它就在 $J$ 的零空间 $\ker(J)$ 中。这是一组协调运动方向的集合：肩、肘、腕的贡献互相抵消。它不意味着某一个关节可以随便转。

由秩—零度定理，

$$
\dim\ker(J)=n-\operatorname{rank}(J).
$$

七自由度做六维位姿任务，只有在 $J$ 满行秩、秩为 6 时，局部零空间才恰好是一维。若只保留三个独立位置约束，零空间维数会是 4。这个维数描述运动学等式；活动的限位或碰撞约束可能禁止其中某些方向。[Modern Robotics 第 5.3 节][mr-singular]

“不改变末端”也有时间尺度。当前 $q$ 上算出的零空间速度，只保证当前的一阶任务速度为零。用有限周期积分后，Jacobian 已经变了，高阶项、离散误差和跟踪误差会造成漂移。因此要重新计算 Jacobian，并用任务反馈修正。尤其在奇异点，瞬时零空间变大，未必意味着能沿这些方向持续运动而保持末端不变。

## 冗余和奇异，是两个问题

冗余描述相对任务还剩多少关节运动自由；奇异描述当前位形丢失了通常拥有的任务运动能力。对选定的任务 Jacobian，记它在机构允许位形中通常能达到的最大秩为 $r_{\max}$。奇异位形满足

$$
\operatorname{rank}(J(q))<r_{\max}.
$$

所以“秩小于 6”不是通用判据。二连杆位置任务的 Jacobian 是 $2\times2$，通常秩为 2；伸直时降到 1，才发生奇异。七自由度的冗余机械臂，也会有自己的奇异位形。[同节的平面机构示例][mr-singular]

用奇异值分解 $J=U\Sigma V^\mathsf T$ 看局部反解：沿某个左奇异向量的任务速度分量，需要除以对应非零奇异值 $\sigma_i$，才得到关节空间中相应的速度分量。$\sigma_i$ 很小，这个方向的要求就可能被放大。不是所有末端方向都会放大，目标速度必须在那个方向上有分量。

六维任务混有米与弧度，奇异值大小还依赖任务尺度和关节尺度。换单位就可能改变“接近”的数值，不能跨定义照搬阈值；可先对任务速度归一化，再比较同一约定下的奇异值。精确的秩则不因可逆尺度变换而改变。

奇点也不等于“没有 IK 解”。二连杆伸直时，$q=(0,0)$ 正好到达 $(2,0)$ m，位置解明明存在；此时所有关节只能产生瞬时 y 向末端速度，无法实现非零 x 向速度。丢失的是某个瞬时运动方向。

## 伪逆能选一个解，阻尼会改变这个选择

忽略不等式约束，Moore–Penrose 伪逆给出

$$
\dot q=J^\dagger v+(I-J^\dagger J)z.
$$

这里 $v$ 是期望任务速度，$z\in\mathbb R^n$ 是候选关节速度，$I$ 是 $n\times n$ 单位阵。若 $v$ 在 $J$ 的值域内，第一项能精确实现它，且是欧氏范数最小的关节速度；满行秩是任意任务速度都可实现的充分条件。这一结论尚未考虑速度、限位等约束。

若 $v$ 不在值域内，第一项最小化 $\|J\dot q-v\|_2$，并在所有最小二乘解中具有最小范数。第二项把 $z$ 投影到零空间，不改变当前任务残差。例如取 $z=k(q_{\mathrm{ref}}-q)$，就会尝试往参考姿态靠拢，但真正能执行的是其投影。[Buss 讲义第 4 节][buss]

上面的欧氏最小二乘隐含任务尺度。对混合平移与旋转的任务，应先选尺度矩阵 $S$，用 $\widetilde J=SJ$、$\widetilde v=Sv$ 应用同样的公式；“最小误差”才有明确含义。

为了抑制小奇异值方向的速度，可以加入阻尼最小二乘（DLS）：

$$
\min_{\dot q}\ \|J\dot q-v\|_2^2+\lambda^2\|\dot q\|_2^2,
\qquad
\dot q=J^\mathsf T(JJ^\mathsf T+\lambda^2I)^{-1}v,
\quad\lambda>0.
$$

奇异值方向的增益从 $1/\sigma_i$ 变成 $\sigma_i/(\sigma_i^2+\lambda^2)$。速度放大受到抑制，任务跟踪也会让步；阻尼本身不提供指定的关节速度上限。[Buss 第 5、6 节][buss]

把阻尼逆记为 $J_\lambda^\#$。此时 $I-J_\lambda^\#J$ 通常不再是严格的零空间投影，$J(I-J_\lambda^\#J)$ 一般不为零。用它安排姿态调整，可能影响主任务，不能仍然声称“完全不动末端”。

### 把速度和误差算出来

仍取两根 1 m 连杆，只跟踪二维位置，令 $q_1=0°$、$q_2=1°$，目标速度为基座系 $v=(0.01,0)$ m/s。由 FK 求导：

$$
J=\begin{bmatrix}
-l_1\sin q_1-l_2\sin(q_1+q_2)&-l_2\sin(q_1+q_2)\\
l_1\cos q_1+l_2\cos(q_1+q_2)&l_2\cos(q_1+q_2)
\end{bmatrix}.
$$

这个位置任务中 $J$ 的单位是 m/rad，取 $\lambda=0.05$ m/rad，使阻尼项量纲相容。下面是独立可运行的核心计算：

```python
import numpy as np

q1, q2 = np.deg2rad([0.0, 1.0])
l1 = l2 = 1.0                          # m
v = np.array([0.01, 0.0])               # m/s
lam = 0.05                            # m/rad
J = np.array([
    [-l1*np.sin(q1)-l2*np.sin(q1+q2), -l2*np.sin(q1+q2)],
    [ l1*np.cos(q1)+l2*np.cos(q1+q2),  l2*np.cos(q1+q2)],
])
u_pinv = np.linalg.pinv(J, rcond=1e-12) @ v
u_dls = J.T @ np.linalg.solve(J @ J.T + lam**2*np.eye(2), v)
for u in (u_pinv, u_dls):
    print(u, np.linalg.norm(J @ u - v))
```

实际运行得到下表。残差是当前线性速度任务的 $\|J\dot q-v\|_2$，不是积分后的末端位置误差。

| 肘角 $q_2$ | 伪逆 $\dot q$（rad/s） | 阻尼 $\dot q$（rad/s） | 伪逆残差（m/s） | 阻尼残差（m/s） |
| ---: | --- | --- | ---: | ---: |
| 30° | (0.017321, −0.037321) | (0.016490, −0.035681) | 小于 $10^{-12}$ | 0.000425 |
| 5° | (0.114301, −0.229038) | (0.043123, −0.086737) | 小于 $10^{-12}$ | 0.006207 |
| 1° | (0.572900, −1.145887) | (0.013588, −0.027280) | 小于 $10^{-12}$ | 0.009762 |
| 0.1° | (5.729572, −11.459153) | (0.001392, −0.002794) | 小于 $10^{-12}$ | 0.009998 |
| 0° | (0, 0) | (0, 0) | 0.010000 | 0.010000 |

![接近伸直时，伪逆和阻尼解的关节速度范数与任务残差曲线](/media/robot-ik-nullspace-qp/assets/speed-residual.svg)

横轴越往左越接近伸直，曲线不包含恰好 0°。1° 时最小奇异值约为 0.007805 m/rad；阻尼虽然让关节慢了下来，也几乎放弃了要求的 x 向速度。恰好 0° 时，伪逆会丢弃不可实现的分量，给出零速度；这与趋近零之前速度越来越大不矛盾。实际计算还受伪逆截断阈值影响。

可下载<a href="/media/robot-ik-nullspace-qp/numerical-example.py" download="numerical-example.py">完整脚本</a>、[原始输出](/media/robot-ik-nullspace-qp/results.csv)和[验证记录](/media/robot-ik-nullspace-qp/verification.json)。将脚本保存到本地目录，并安装 NumPy。运行 `python3 numerical-example.py` 可重建结果与两图；本次环境为 Python 3.10.12、NumPy 1.21.5，并用 FK 中心差分与解析逆解交叉核验。它是离线运动学算例，不包含关节限速、动力学或真机控制。

## 下一周期怎样既跟目标，又不越过限位

伪逆给出了一个方向，执行还要回答：“这一轮究竟允许多快？”现在始终以关节速度 $u=\dot q\in\mathbb R^n$ 为决策变量，把要求写成一个 differential IK QP。

先定义位置误差 $e_p=p_d-p$，单位 m。令 $R,R_d$ 都把末端坐标映射到基座系，旋转误差采用

$$
e_R=\operatorname{Log}(R_dR^\mathsf T)^\vee,
\qquad
v^*=\begin{bmatrix}k_p e_p\\k_R e_R\end{bmatrix}.
$$

$\operatorname{Log}$ 是旋转矩阵对数，$\vee$ 把反对称矩阵取成旋转向量；$e_R$ 在基座系表达，单位 rad。$k_p,k_R>0$ 单位 $\mathrm{s}^{-1}$。这里把目标视为一轮内固定，用误差产生修正速度；它不是把旋转向量导数直接当角速度。接近 180° 时对数分支需要连续性处理，大误差也宜分步跟踪。这里采用分开的平移与旋转反馈；[Modern Robotics 的位姿 IK][mr-ik2]则用整体变换的对数构造 body twist，两者的误差与 Jacobian 不能混用。

不能直接把 $\|T(q)-T_d\|$ 当作无需解释的物理距离：矩阵里既有米，又有无量纲旋转元素。为明确权衡，选速度尺度 $v_0$（m/s）、$\omega_0$（rad/s），令

$$
S=\operatorname{diag}(v_0^{-1}I_3,\omega_0^{-1}I_3),\quad
D=\operatorname{diag}(u_{0,1}^{-1},\ldots,u_{0,n}^{-1}),\quad
u_{\mathrm{post}}=K_q(q_{\mathrm{ref}}-q).
$$

$u_{0,i}>0$ 是各关节的速度尺度，单位 rad/s；$K_q$ 是单位 $\mathrm{s}^{-1}$ 的对角增益。姿态差须遵守前述连续角与限位约定。$S$ 与 $D$ 将残差归一化，因此下面的 $\alpha\ge0,\beta>0$ 可取无量纲权重：

$$
\begin{aligned}
\min_u\quad&\frac12\|S(Ju-v^*)\|_2^2
+\frac\alpha2\|D(u-u_{\mathrm{post}})\|_2^2
+\frac\beta2\|Du\|_2^2\\
\text{s.t.}\quad&q_{\min}\le q+\Delta t\,u\le q_{\max},\\
&\dot q_{\min}\le u\le\dot q_{\max}.
\end{aligned}
$$

第一项跟踪末端，第二项偏好参考姿态，第三项抑制过大的速度。若还要减少周期之间的突变，可以另加归一化的 $u-u_{\mathrm{prev}}$ 代价，或显式加速度约束；仅仅惩罚速度，不保证速度变化平滑。“远离限位”的偏好也可用代价表达，但真正不允许越过的边界应作为约束。

$\Delta t>0$ 是本轮保持该速度的时间，单位 s。对这些旋转关节，位置与速度约束合并为逐元素上下界：

$$
\ell=\max\!\left(\dot q_{\min},\frac{q_{\min}-q}{\Delta t}\right),\qquad
h=\min\!\left(\dot q_{\max},\frac{q_{\max}-q}{\Delta t}\right),\qquad
\ell\le u\le h.
$$

例如某关节离上限还有 0.002 rad，周期 0.01 s，那么下一步的位置约束要求它正向不超过 0.2 rad/s，即使电机速度上限是 1 rad/s。时间步长取错，约束就失去原本含义。对无限位连续关节，相应位置边界应省略。

固定当前 $q,J$ 后，目标函数可以展开为标准形式 $\tfrac12u^\mathsf THu+c^\mathsf Tu$，其中

$$
H=J^\mathsf TS^\mathsf TSJ+(\alpha+\beta)D^\mathsf TD,\qquad
c=-J^\mathsf TS^\mathsf TSv^*-\alpha D^\mathsf TD u_{\mathrm{post}}.
$$

这里 $H\succ0$。只要约束可行，这个凸 QP 有唯一的全局最优解；它只是当前局部模型的最优速度，不是原始非线性位置 IK 的全局最优解。一般 $T(q)$ 非线性，不能因为目标里有平方就把位置 IK 笼统称为 QP。[Pink 的 QP 构造源码][pink]提供了实际建模与求解分层的例子。

上述小问题没有建模碰撞、力矩与制动距离。即使增加线性化碰撞约束，也要考虑模型误差、有限步长与反馈滞后，不能把一轮可行当作整条路径安全。浮动基座或四元数配置还应使用相应流形积分，不能照搬这里的 $q+\Delta t\,u$。

## 任务冲突时，该牺牲哪一个

加权 QP 允许任务按权重折中。把末端权重加得很大，通常仍不等于严格优先级：有限权重允许低层收益交换高层误差，还可能恶化数值条件。

| 方式 | 怎样处理姿态偏好 | 适合怎样的需求 |
| --- | --- | --- |
| 加权 QP | 与末端跟踪共同进入代价函数 | 可以明确接受任务间折中，并需要统一处理线性约束 |
| 零空间次任务 | 把候选姿态速度投影到主任务零空间 | 主任务等式结构清楚，次任务只能使用剩余运动方向 |
| HQP／严格层级优化 | 在保留高层最优结果的可行集合内优化下一层 | 明确要求低层不能损害高层结果，并需要处理多层任务或不等式 |

普通零空间公式没有自动处理限位；投影后的速度再逐关节裁剪，一般会破坏主任务。HQP 则按词典序组织多个优化层，在数值容差内保留高层已达到的最优结果。如果目标不可达，高层最优值仍可能有残差；如果硬约束互相矛盾，HQP 同样会遇到不可行问题。[Escande、Mansard、Wieber 的 HQP 论文][hqp]

先区分硬约束和任务目标。关节范围、速度上限，以及项目规定不可违反的碰撞约束，应限定可行集合；在集合内尽量追踪末端，再优化姿态。高优先级任务也可能只能做到最小残差，不能默认“精确到达目标”永远压过物理限制。

前面的末端跟踪本来就是软目标。若把它写成 $Ju-v^*=s$ 并惩罚松弛变量 $s$，就能显式记录允许牺牲的任务速度。哪些分量能松、最多松多少，应由任务定义；不能悄悄给硬限位加松弛来换取求解成功。

控制循环应检查求解状态、耗时、残差和实际约束违反量。超时、不可行或出现非有限数时，不要把未验收的迭代结果当指令，也不要盲目续发上一轮速度。进入系统已验证的保持、受控减速或停止流程，并记录触发原因；具体动作取决于位置、速度或力矩接口，发零值不总意味着停住。[OSQP 状态与收敛说明][osqp]

## 软件在这条链的哪一层

下面列的是本次查阅版本，不表示最新版，也不是性能排名。调用关系通常是“机器人模型与任务 → differential IK 建模 → 通用 QP 后端 → 验收与积分 → 控制接口”。

| 工具及查阅版本 | 所在层与职责 |
| --- | --- |
| Pink `v3.1.0` | 机器人 differential IK 工具；组合任务、限制与正则化，经 `qpsolvers` 调 QP 后端。[源码][pink] |
| Mink `v0.0.5` | 机器人 differential IK 工具；构造任务 QP，经 `qpsolvers` 求解。[源码][mink] |
| OSQP `v1.0.0` | 通用凸 QP 求解器，接收矩阵、线性项与约束，不负责定义机器人位姿误差。[该版本文档源码][osqp-version] |
| qpOASES `releases/3.2.1` | 通用 QP 求解器，采用 online active set strategy。[版本说明][qpoases] |
| ProxQP，ProxSuite `v0.6.7` | 通用凸 QP 求解器，处理二次目标与线性等式、不等式。[版本说明][proxqp] |
| TRAC-IK，ROS Rolling 文档 `2.2.0` | 输入关节种子、目标位姿与限位等，输出 IK 关节解；是另一类 IK 工具，不是可直接互换的通用 QP 后端。[官方接口][trac] |

Pink 和 Mink 的这两个版本在内部求关节切空间增量，再除以周期返回速度；本文选择速度作决策变量，不能把两者的参数不经换算直接照抄。默认限制也不同：所查 Pink 默认加入配置和速度限制，Mink 默认只加入配置限制，不能因为用了库就假定所有约束已启用。后端是否可用，还取决于适配器版本与安装选项。

讨论素材中的“qt / dtop”只是发音猜测，没有证据确认名称，本文不据此归类工具。

## 再看那次“大幅转动”

下面是针对开篇假设的排查方向，不是对某台机器的故障诊断。各项日志都要带时间戳、坐标系与单位，并区分目标、求解输出和实测值。

| 现象 | 应记录的数据 | 可能原因 | 处理方向 |
| --- | --- | --- | --- |
| 位置到了，末端朝向仍变化 | 任务行选择、姿态目标、位置与旋转残差、权重 | 只约束位置，或姿态权重太低 | 先确认是否真的要求完整位姿，再补任务或重设权衡 |
| 末端基本不动，肘部缓慢调整 | 实测 $q,\dot q$、参考姿态、次任务输出、$J\dot q$ | 冗余姿态优化；缺少偏好或积分误差也可能导致漂移 | 核对次任务是否预期，持续反馈末端误差 |
| 小末端速度对应大关节速度 | 同尺度 Jacobian 的奇异值、目标速度方向、阻尼、约束激活情况 | 接近任务奇异，目标落在弱运动方向 | 降低该方向要求，调整路径或姿态，加入阻尼与显式限速 |
| 关节解突然跳变 | 初值、候选解、展开角、编码器圈数、限位、FK | 换分支、角度 wrap，或接口对圈数理解不同 | 先处理角度语义，再检查连续选解与过渡路径 |
| 一使能就大动 | 使能前后实测状态、首个目标、缓存时间、控制器积分与插补状态 | 旧目标、默认零姿态、控制器初始化不一致 | 按控制器约定从当前状态初始化目标，清理旧命令并平滑接入 |
| 指令与实测幅度、方向或频率对不上 | 原始 action、解码后目标、关节顺序、单位、坐标系、实际周期 | 度／弧度、绝对／增量、坐标系或周期错误；也可能是伺服问题 | 沿接口逐层对账；指令正确再查跟踪与执行层 |

如果日志里只有末端轨迹，就无法判断肘部为何运动。把目标解释、IK 输入输出、约束状态与底层反馈一起留下，下一次看到“末端只动了一点”，才有依据指出变化发生在哪一层。

## 参考资料

1. Kevin M. Lynch, Frank C. Park. *Modern Robotics: Mechanics, Planning, and Control*, 2017。官方配套讲解：[空间 Jacobian][mr-jac]、[奇异与冗余][mr-singular]、[数值 IK（一）][mr-ik]、[数值 IK（二）][mr-ik2]。本文采用的几何速度排列与教材空间 twist 不同，已在正文说明。
2. Samuel R. Buss. *Introduction to Inverse Kinematics with Jacobian Transpose, Pseudoinverse and Damped Least Squares methods*，2009-10-07 修订讲义，第 4—6 节。[作者 PDF][buss]。用于伪逆、零空间与 DLS，不作为关节限位或碰撞安全的依据。
3. Adrien Escande, Nicolas Mansard, Pierre-Brice Wieber. *Hierarchical quadratic programming: Fast online humanoid-robot motion generation*. IJRR, 2014。[论文][hqp]。用于严格任务层级与等式、不等式约束；本次通过[书目信息与作者摘要](https://api.crossref.org/works/10.1177/0278364914521306)核对，未取得全文，不引用实现细节或性能数字。
4. MoveIt 官方文档：[Motion Planning][planning]。用于区分终点 IK 与路径规划职责。
5. [Pink v3.1.0][pink]、[Mink v0.0.5][mink]：核对任务 QP、限制默认值、`qpsolvers` 调用及增量到速度转换。
6. [OSQP][osqp]、[qpOASES 3.2.1][qpoases]、[ProxSuite v0.6.7 / ProxQP][proxqp]：核对通用 QP 定位；[TRAC-IK 2.2.0][trac]：核对种子、目标位姿、返回关节解的接口。

[mr-jac]: https://modernrobotics.northwestern.edu/nu-gm-book-resource/5-1-1-space-jacobian/
[mr-singular]: https://modernrobotics.northwestern.edu/nu-gm-book-resource/5-3-singularities/
[mr-ik]: https://modernrobotics.northwestern.edu/nu-gm-book-resource/6-2-numerical-inverse-kinematics-part-1-of-2/
[mr-ik2]: https://modernrobotics.northwestern.edu/nu-gm-book-resource/6-2-numerical-inverse-kinematics-part-2-of-2/
[buss]: https://mathweb.ucsd.edu/~sbuss/ResearchWeb/ikmethods/iksurvey.pdf
[hqp]: https://doi.org/10.1177/0278364914521306
[planning]: https://moveit.picknik.ai/main/doc/concepts/motion_planning.html
[pink]: https://github.com/stephane-caron/pink/blob/v3.1.0/pink/solve_ik.py
[mink]: https://github.com/kevinzakka/mink/blob/v0.0.5/mink/solve_ik.py
[osqp]: https://osqp.org/docs/solver/index.html
[osqp-version]: https://github.com/osqp/osqp/blob/v1.0.0/docs/solver/index.rst
[qpoases]: https://github.com/coin-or/qpOASES/blob/releases/3.2.1/README
[proxqp]: https://github.com/Simple-Robotics/proxsuite/blob/v0.6.7/README.md
[trac]: https://docs.ros.org/en/rolling/p/trac_ik_lib/
