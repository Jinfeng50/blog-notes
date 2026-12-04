import sys
import cv2
import numpy as np


def H(R, t):
    M = np.eye(4, dtype=np.float64)
    M[:3, :3] = np.asarray(R).reshape(3, 3)
    M[:3, 3] = np.asarray(t).reshape(3)
    return M


def invH(M):
    R, t = M[:3, :3], M[:3, 3]
    return H(R.T, -R.T @ t)


def from_rt(rvec, tvec):
    R, _ = cv2.Rodrigues(np.asarray(rvec, dtype=float).reshape(3, 1))
    return H(R, tvec)


def fit(P, Q):
    R, t = cv2.calibrateHandEye(
        [p[:3, :3].copy() for p in P],
        [p[:3, 3:4].copy() for p in P],
        [q[:3, :3].copy() for q in Q],
        [q[:3, 3:4].copy() for q in Q],
        method=cv2.CALIB_HAND_EYE_PARK)
    X = H(R, t)
    if not np.isfinite(X).all():
        raise ValueError('求解失败，请检查运动退化和输入数据')
    return X


def pose_error(M, N):
    dt = np.linalg.norm(M[:3, 3] - N[:3, 3])
    c = (np.trace(M[:3, :3].T @ N[:3, :3]) - 1) / 2
    da = np.degrees(np.arccos(np.clip(c, -1.0, 1.0)))
    return dt, da


def mean_pose(Ms):
    U, _, Vt = np.linalg.svd(np.sum(Ms[:, :3, :3], axis=0))
    R = U @ np.diag([1.0, 1.0, np.linalg.det(U @ Vt)]) @ Vt
    return H(R, Ms[:, :3, 3].mean(axis=0))


def report(name, P, Q, X, Yref):
    board = np.array([pose_error(p @ X @ q, Yref)
                      for p, q in zip(P, Q)])
    motion = []
    for i in range(len(P)):
        for j in range(i + 1, len(P)):
            A = invH(P[j]) @ P[i]
            B = Q[j] @ invH(Q[i])
            motion.append(pose_error(A @ X, X @ B))
    for label, errors in [('board', board), ('AX-XB', np.array(motion))]:
        rms = np.sqrt(np.mean(errors**2, axis=0))
        print(name, label, 'RMS [m, deg]:', rms,
              'max [m, deg]:', errors.max(axis=0))


def demo_data():
    # 无噪声合成模型：P_i X_true Q_i = Y_true，长度单位为米。
    X_true = from_rt([0.2, -0.15, 0.1], [0.04, -0.03, 0.09])
    Y_true = from_rt([0.0, 0.0, 0.2], [0.5, 0.1, 0.3])
    P, rv, tv = [], [], []
    for i in range(24):
        a = 2 * np.pi * i / 24
        q = from_rt([0.35*np.sin(a), 0.4*np.cos(a),
                     0.2*np.sin(2*a)],
                    [0.06*np.sin(a), 0.04*np.cos(2*a),
                     0.6 + 0.08*np.cos(a)])
        P.append(Y_true @ invH(q) @ invH(X_true))
        rv.append(cv2.Rodrigues(q[:3, :3])[0].ravel())
        tv.append(q[:3, 3])
    return (np.array(P), np.array(rv), np.array(tv),
            np.arange(24) % 4 == 0, X_true)


if __name__ == '__main__':
    # python handeye.py --demo 或 python handeye.py captures.npz
    if len(sys.argv) != 2:
        raise SystemExit('用法：python handeye.py --demo 或 captures.npz')
    if sys.argv[1] == '--demo':
        P, rv, tv, valid, X_true = demo_data()
    else:
        with np.load(sys.argv[1], allow_pickle=False) as d:
            P = np.asarray(d['B_T_G'], dtype=np.float64)
            rv = np.asarray(d['rvecs_ct'], dtype=np.float64)
            tv = np.asarray(d['tvecs_ct'], dtype=np.float64)
            valid = d['is_validation']
        X_true = None
    n = len(P)
    assert P.shape == (n, 4, 4)
    assert rv.shape == tv.shape == (n, 3)
    assert valid.shape == (n,) and valid.dtype == np.bool_
    assert (~valid).sum() >= 3 and valid.sum() >= 3
    Q = np.array([from_rt(r, t) for r, t in zip(rv, tv)])
    for M in [*P, *Q]:
        assert np.isfinite(M).all()
        assert np.allclose(M[3], [0, 0, 0, 1])
        R = M[:3, :3]
        assert np.allclose(R.T @ R, np.eye(3), atol=1e-6)
        assert np.isclose(np.linalg.det(R), 1.0, atol=1e-6)
    X = fit(P[~valid], Q[~valid])
    Yref = mean_pose(np.array([p @ X @ q
                    for p, q in zip(P[~valid], Q[~valid])]))
    print('G_T_C =\n', X)  # p_G = X @ p_C，齐次坐标
    report('train', P[~valid], Q[~valid], X, Yref)
    report('validation', P[valid], Q[valid], X, Yref)
    if X_true is not None:
        print('synthetic truth error [m, deg]:', pose_error(X, X_true))
