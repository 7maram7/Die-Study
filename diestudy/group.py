"""Group coins into dies from a pair-score matrix. Every method here is deterministic."""
import numpy as np
from scipy.sparse.csgraph import connected_components
from scipy.cluster.hierarchy import linkage,fcluster
from scipy.spatial.distance import squareform
from sklearn.metrics import silhouette_score

def _dist(sim,top=None):
    s=np.array(sim,float);np.fill_diagonal(s,0)
    top=top if top is not None else max(1.,s.max())*1.2   # a self-match is always the strongest possible score
    d=np.clip(top-s,0,None);np.fill_diagonal(d,0);return d

def _sil(d,labels):
    k=len(set(labels))
    return silhouette_score(d,labels,metric='precomputed') if 1<k<len(labels) else -1

def _relabel(labels):
    """0..k-1 in order of first appearance."""
    m={};return np.array([m.setdefault(l,len(m)) for l in labels])

def components(sim,threshold):
    return _relabel(connected_components(np.asarray(sim)>=threshold,directed=False)[1])

def average_linkage(sim,threshold=None,top=None):
    """UPGMA on (top - score). With no threshold, the cut with the best silhouette is used."""
    d=_dist(sim,top);Z=linkage(squareform(d,checks=False),'average')
    if threshold is not None:return _relabel(fcluster(Z,(top if top is not None else d.max())-threshold,'distance'))
    cuts=np.unique(Z[:,2]);best=None
    for c in cuts:
        l=fcluster(Z,c,'distance');s=_sil(d,l)
        if best is None or s>best[0]:best=(s,l)
    return _relabel(best[1])

def label_propagation(sim):
    """Label propagation on the graph (score > t); t chosen by silhouette (method: Cornet et al. 2024)."""
    from sknetwork.clustering import PropagationClustering
    from scipy import sparse
    s=np.array(sim,float);np.fill_diagonal(s,0)
    if s.max()<=0:return np.arange(len(s))        # no two coins match at all: each is a die of its own
    d=_dist(s,s.max());best=None
    ts=range(max(1,int(s.max()))) if len(s)<=300 else np.linspace(0,s.max(),400)[:-1]
    for t in ts:
        l=PropagationClustering().fit_predict(sparse.csr_matrix(s>t));v=_sil(d,l)
        if best is None or v>best[0]:best=(v,l)
    return _relabel(best[1])
