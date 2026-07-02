import multiprocessing as mp
from backend.tools.hardware_accelerator import HardwareAccelerator

def worker(q, ha):
    q.put(ha.has_cuda())

if __name__ == '__main__':
    ha = HardwareAccelerator.instance()
    q = mp.Queue()
    p = mp.Process(target=worker, args=(q, ha))
    p.start()
    p.join()
    print('In subprocess has_cuda:', q.get())
