#!/usr/bin/env python3
"""
Integrate a VASP CHGCAR/PARCHG file along the z (third lattice vector) axis
between two fractional coordinates and return a 2D map in the a-b plane.

Usage:
    python chgcar_zslice.py CHGCAR 0.1 0.2
    python chgcar_zslice.py CHGCAR 0.1 0.2 --mode mean --out slice
    python chgcar_zslice.py CHGCAR 0.1 0.2 --vmin 0.5 --vmax 1.2 --cmap inferno
    
    To add many points and their values
    python3 VASP.CHGCAR.zslice.py CHGCAR_diff 0.37 0.38 --vmin -0.003 --vmax 0.003 --PointsFactor 10000 --Points -1.38448   3.48776 2.81577   4.34231 -2.31335   4.53561 1.87306   5.36897 0.47611   5.07374 4.69589   2.15642 5.53026   1.06976 -0.01405   3.77340
    
    To add many points and the value of an integral (2D) of the slice integral (so 3D) around them
    python3 VASP.CHGCAR.zslice.py CHGCAR_diff 0.37 0.38 --vmin -0.003 --vmax 0.003 --PointsFactor 10000 --Points -1.38448   3.48776 2.81577   4.34231 -2.31335   4.53561 1.87306   5.36897 0.47611   5.07374 4.69589   2.15642 5.53026   1.06976 -0.01405   3.77340 --PointsRadii 0.4 --PointsMode integral

Outputs:
    <out>_matrix.txt  : 2D matrix, rows = NGX (a direction), columns = NGY (b direction)
    <out>_matrix.npy  : same matrix in NumPy format
    <out>_map.png     : 2D colour map
"""
import argparse
import numpy as np
import matplotlib.pyplot as plt
from mpmath import extend
from numpy.ma.core import shape



def read_chgcar(filename):
    """Return (lattice[3x3 in Angstrom], rho[NGX,NGY,NGZ] in e/Angstrom^3)."""
    with open(filename, "r") as f:
        f.readline()                                   # comment line
        scale = float(f.readline().split()[0])
        lattice = np.array([[float(x) for x in f.readline().split()[:3]]
                            for _ in range(3)])
        if scale > 0:
            lattice *= scale
        else:                                          # negative scale = target volume
            lattice *= (abs(scale) / abs(np.linalg.det(lattice))) ** (1 / 3)

        line = f.readline().split()                    # symbols (VASP5) or counts (VASP4)
        if line[0].lstrip("-").isdigit():
            counts = [int(x) for x in line]
        else:
            counts = [int(x) for x in f.readline().split()]
        natoms = sum(counts)

        line = f.readline().strip()
        if line[0].lower() == "s":                     # "Selective dynamics"
            line = f.readline().strip()
        # `line` is now "Direct" or "Cartesian"
        for _ in range(natoms):
            f.readline()

        f.readline()                                   # blank line
        ngx, ngy, ngz = (int(x) for x in f.readline().split())
        npts = ngx * ngy * ngz

        # Only the first block (total density) is read; augmentation data is ignored.
        data = np.fromstring(f.read(), sep=" ", count=npts)
        if data.size != npts:
            raise ValueError(f"Expected {npts} values, found {data.size}")

    volume = abs(np.linalg.det(lattice))
    # VASP stores rho * V_cell, x index running fastest -> Fortran order
    rho = data.reshape((ngx, ngy, ngz), order="F") / volume
    return lattice, rho


def integrate_z(lattice, rho, z_min, z_max, mode="integral"):
    """
    Sum the density over grid planes with z_min <= k/NGZ < z_max (fractional z).

    mode = "integral": sum(rho) * dz   -> e/Angstrom^2 (dz = |c|/NGZ)
    mode = "mean"    : mean(rho)       -> e/Angstrom^3
    """
    ngz = rho.shape[2]
    if not (0.0 <= z_min < z_max <= 1.0):
        raise ValueError("Need 0 <= z_min < z_max <= 1 (fractional coordinates)")
    k0 = int(np.ceil(z_min * ngz - 1e-9))
    k1 = int(np.ceil(z_max * ngz - 1e-9))
    if k1 <= k0:
        raise ValueError("Slice is thinner than one grid plane; widen the range.")

    block = rho[:, :, k0:k1]
    print(f"Using grid planes k = {k0} ... {k1 - 1} of {ngz} "
          f"(z = {k0 / ngz:.4f} ... {(k1 - 1) / ngz:.4f})")

    if mode == "mean":
        return block.mean(axis=2)
    dz = np.linalg.norm(lattice[2]) / ngz
    return block.sum(axis=2) * dz


def plot_map(lattice, mat, title, cbar_label, filename, vmin=None, vmax=None, cmap="viridis"):
    """Plot in Cartesian x-y (handles non-orthogonal a/b vectors)."""
    ngx, ngy = mat.shape
    u = np.arange(ngx + 1) / ngx
    v = np.arange(ngy + 1) / ngy
    U, V = np.meshgrid(u, v, indexing="ij")
    X = U * lattice[0, 0] + V * lattice[1, 0]
    Y = U * lattice[0, 1] + V * lattice[1, 1]

    fig, ax = plt.subplots(figsize=(6, 5))
    # Values outside [vmin, vmax] are clipped to the end colours; the colour bar
    # shows arrows (extend) so it is clear the scale is truncated.
    if vmin is not None and vmax is not None:
        extend = "both"
    elif vmin is not None:
        extend = "min"
    elif vmax is not None:
        extend = "max"
    else:
        extend = "neither"
    m = ax.pcolormesh(X, Y, mat, shading="flat", cmap=cmap, vmin=vmin, vmax=vmax)
    ax.set_aspect("equal")
    ax.set_xlabel("x (Å)")
    ax.set_ylabel("y (Å)")
    ax.set_title(title)
    fig.colorbar(m, ax=ax, label=cbar_label, extend=extend)
    fig.tight_layout()
    fig.savefig(filename, dpi=200)
    return fig

def AddValue(iX, iY, iZ, iPoint):
    """
    Return (index, ZZ[index]) for the point in (XX, YY) closest to `point` = [a, b].
    If `tol` is given, raise ValueError when the closest point is farther than tol.
    """
    XX, YY, ZZ = np.asarray(iX), np.asarray(iY), np.asarray(iZ)
    a, b = iPoint
    dist2 = (XX - a) ** 2 + (YY - b) ** 2
    idx = int(np.argmin(dist2))
    print('  > Searching '+str(iPoint).ljust(22) + 
          ' -> found point ' + '{:.4f}'.format(XX[idx]).rjust(8) + ' , ' + 
          '{:.4f}'.format(YY[idx]).rjust(8) +f' -> {ZZ[idx]} e/A2')
    return idx

def AddIntegral(iX, iY, iZ, iPoint, iRadii):
    XX, YY, ZZ = np.asarray(iX), np.asarray(iY), np.asarray(iZ)
    a, b = iPoint
    iArea = 3.14159265*(iRadii**2)
    dist2 = (XX - a) ** 2 + (YY - b) ** 2
    sumList = [i for i,j in zip(ZZ, dist2) if j <= iRadii**2]
    
    print('  > Searching '+str(iPoint).ljust(22) + 
          f' -> found {len(sumList)} points : ' + 
          'area = ' + '{:.4f}'.format(iArea) + f' ->  sum = {sum(sumList)} , ')    
    return sum(sumList)

def MyPlot(iLattice, iMat, filename, iMin=False, iMax=False, nLevels=20, title='title', addPoints=False, iFactor=1, iRadii = 0.5, iPointMode = 'value', cmap="viridis", textcolor='k'):

    Resolution = shape(iMat)
    xPlot = []; yPlot = []; zPlot = []
    for iX, X in enumerate(iMat):
        for iY, Y in enumerate(X):
            xPlot.append((iX + 1) * iLattice[0][0] / Resolution[0] + (iY + 1) * iLattice[1][0] / Resolution[1])
            yPlot.append((iX + 1) * iLattice[0][1] / Resolution[0] + (iY + 1) * iLattice[1][1] / Resolution[1])
            zPlot.append(Y)

    if iMin:
        pMin = iMin
    else:
        pMin = min(zPlot)

    if iMax:
        pMax = iMax
    else:
        pMax = max(zPlot)


    levels = np.linspace(min(pMin, pMax), max(pMin, pMax), nLevels + 1)
    print('  > Levels : ')
    print(levels)
    print(f"  Plotting scale between {levels[0]} and {levels[-1]}")
    print(f"  Actual zone limits {min(zPlot)} and {max(zPlot)}")


    fig, ax = plt.subplots()

    # ax.plot(xPlot, yPlot, '.', markersize=2, color='grey')
    ax.tricontour(xPlot, yPlot, zPlot, levels=levels, linewidths=0.5, colors='k', norm='log', alpha=.5)
    bar = ax.tricontourf(xPlot, yPlot, zPlot, levels=levels, cmap=cmap, extend='both')
    
    
    if addPoints:
        if iPointMode == 'value':
            for iPoint in addPoints:
                idx = AddValue(xPlot, yPlot, zPlot, iPoint)
                plt.annotate('{:+.1f}'.format(zPlot[idx]*iFactor), (xPlot[idx], yPlot[idx]), xycoords=('data', 'data'),
                ha='center', va='center', color=textcolor, fontsize=6)
        elif iPointMode == 'integral':
            for iPoint in addPoints:
                idx = AddValue(xPlot, yPlot, zPlot, iPoint)
                iInt = AddIntegral(xPlot, yPlot, zPlot, iPoint, iRadii)
                plt.annotate('{:+.1f}'.format(iInt*iFactor), (xPlot[idx], yPlot[idx]), xycoords=('data', 'data'),
                ha='center', va='center', color=textcolor, fontsize=6)

        if not iFactor == 1:
            plt.annotate(f'* Annotated values, factor '+'{:.2e}'.format(1/iFactor), (0.1, 1.1), xycoords='axes fraction', 
            ha='left', va='bottom')
    
    fig.colorbar(bar)
    ax.axis('square')
    minmin = min(min(xPlot), min(yPlot))
    maxmax = max(max(xPlot), max(yPlot))
    plt.xlim([minmin, maxmax])
    plt.ylim([minmin, maxmax])
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.spines['bottom'].set_visible(False)
    ax.spines['left'].set_visible(False)
    plt.title(title)
    fig.savefig(filename, dpi=300)

    plt.show()

def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("file", help="CHGCAR (or PARCHG) file")
    p.add_argument("zmin", type=float, help="lower fractional z limit")
    p.add_argument("zmax", type=float, help="upper fractional z limit")
    p.add_argument("--mode", choices=["integral", "mean"], default="integral")
    p.add_argument("--out", default="zslice", help="output prefix")
    p.add_argument("--vmin", type=float, default=None, help="lower colour-scale limit")
    p.add_argument("--vmax", type=float, default=None, help="upper colour-scale limit")
    p.add_argument("--cmap", default="viridis", help="matplotlib colormap name")
    p.add_argument("--show", action="store_true", help="show the plot window")
    p.add_argument("--Points", type=float, nargs="+", default=None,
               metavar="V", help="x1 y1 x2 y2 ... (fractional coordinates)")
    p.add_argument("--PointsFactor", type=float, default=1, help="factor for points")
    p.add_argument("--PointsRadii", type=float, default=1.0, help="factor for points integral")
    p.add_argument("--PointsMode", choices=['integral', 'value'], default='value', help="points show value or integral")
    p.add_argument("--TextColor", type=str, default='k', help="color for points")

    a = p.parse_args()
    
    textcolor = a.TextColor
    
    points = False
    if a.Points is not None:
        if len(a.Points) % 2 != 0:
            p.error("--Points needs an even number of values: x1 y1 x2 y2 ...")
        points = [(a.Points[i], a.Points[i + 1]) for i in range(0, len(a.Points), 2)]

    lattice, rho = read_chgcar(a.file)
    print(f"Grid: {rho.shape}, total electrons ≈ "
          f"{rho.sum() * abs(np.linalg.det(lattice)) / rho.size:.4f}")

    mat = integrate_z(lattice, rho, a.zmin, a.zmax, a.mode)

    np.save(f"{a.out}_matrix.npy", mat)
    np.savetxt(f"{a.out}_matrix.txt", mat, fmt="%.6e",
               header=f"rows=NGX (a), cols=NGY (b); z in [{a.zmin}, {a.zmax}]; mode={a.mode}")

    label = "e/Å²" if a.mode == "integral" else "e/Å³"
    plot_map(lattice, mat, f"Integrated density, z = {a.zmin}–{a.zmax}", label,
             f"{a.out}_map.png", vmin=a.vmin, vmax=a.vmax, cmap=a.cmap)

    MyPlot(lattice, mat, f"{a.out}_map2.png",
           iMin=a.vmin, iMax = a.vmax, title=f"Integrated density, z = {a.zmin}–{a.zmax}", addPoints=points, iFactor=a.PointsFactor, iRadii = a.PointsRadii, iPointMode = a.PointsMode, cmap=a.cmap, textcolor=a.TextColor)
    
           
    print(f"Data range: min = {mat.min():.4e}, max = {mat.max():.4e}")
    print(f"Saved {a.out}_matrix.txt, {a.out}_matrix.npy, {a.out}_map.png, {a.out}_map2.png")
    if a.show:
        plt.show()


if __name__ == "__main__":
    main()
