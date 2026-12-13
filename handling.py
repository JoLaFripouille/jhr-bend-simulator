"""Mouvements de présentation de M01 entre deux plis, sans déformation."""
import numpy as np


def ease(t):
    x=min(1.,max(0.,t))
    return x*x*(3-2*x)


def center(p):
    return (p.min(axis=0)+p.max(axis=0))/2


def tilt(p,angle):
    c,s=np.cos(angle),np.sin(angle)
    return p @ np.array([[1,0,0],[0,c,s],[0,-s,c]])


def yaw(p,angle):
    c,s=np.cos(angle),np.sin(angle)
    return p @ np.array([[c,s,0],[-s,c,0],[0,0,1]])


class Transfer:
    def __init__(self,start,end,angle):
        self.start=start
        self.end=end
        self.angle=np.radians(angle)
        level=tilt(start,-np.pi/4)
        self.origin=center(level)
        self.local=level-self.origin
        self.target=center(end)
        if not np.allclose(yaw(self.local,self.angle)+self.target,end,atol=.001):
            raise ValueError("Les deux poses du transfert ne sont pas superposables")
        radius=np.linalg.norm(self.local[:,:2],axis=1).max()
        self.clearance=radius+170

    def at(self,u):
        if u<.24:
            # Remise à l'horizontale en dégageant la matrice.
            p=tilt(self.start,-np.pi/4*ease((u-.04)/.20))
            p[:,2]+=(self.target[2]-self.origin[2]+18)*ease(u/.12)
            return p
        if not self.angle:
            # Deux plis consécutifs de même orientation, sans grand retrait pour pivoter.
            ref=self.origin+(self.target-self.origin)*ease((u-.24)/.71)
            ref[2]=self.target[2]+18*(1-ease((u-.95)/.05))
            return self.local+ref
        turn=ease((u-.39)/.36)
        p=yaw(self.local,self.angle*turn)
        ref=self.origin*(1-turn)+self.target*turn
        back=ease((u-.24)/.16)
        insert=ease((u-.74)/.21)
        ref[1]=(1-back)*self.origin[1]+(back-insert)*self.clearance+insert*self.target[1]
        ref[2]=self.target[2]+18*(1-ease((u-.95)/.05))+20*np.sin(np.pi*turn)
        return p+ref
