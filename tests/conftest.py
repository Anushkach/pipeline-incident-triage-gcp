"""Use one maths thread. These models are tiny and many threads make the tests about 20 times slower."""
import os

for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ.setdefault(name, "1")
