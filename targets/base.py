"""Base class for LocalRAB targets; see targets/__init__.py for the interface."""


class Target:
    name = ""
    kind = "classifier"
    fields = ()

    def features(self, cols):
        raise NotImplementedError

    def label(self, obs):
        raise NotImplementedError

    def new_acc(self, shape):
        raise NotImplementedError

    def step(self, A, F, vt):
        raise NotImplementedError

    def product(self, acc, names):
        raise NotImplementedError

    def site_log(self, F, sites):
        return {}

    # optional hooks (no-ops for ptype)
    rrfs = {}                    # extra RRFS .idx regexes per file kind, see sources.add_fields

    @staticmethod
    def grib(d, pick):
        """Extra fields for F from a decoded file; d and pick as in run.py."""
        return {}

    def set_grid(self, lat, lon):
        self.lat, self.lon = lat, lon

    report = None                # report(odir, lat, lon, acc, names, valid, points, home, towns, info) -> summary block
