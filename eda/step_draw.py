"""Draw a part's 3D model (STEP) from its datasheet rows, for `eda.step draw <Value>` (docs/CLI.md section 17).

One shape: two chip capacitors stacked in a metal frame ([model] draw = "stacked_frame"). Outside length and width are the
nominal rows, the height is the HIGHEST one (for clearance), the foot of the frame is row `term_l`. What the maker does not
dimension is a DRAWING CHOICE below: it shapes the picture and is not datasheet data. No other model is copied.
"""

import math

DRAWN = "drawn by eda.step from the datasheet dimensions"
# DRAWING CHOICES, mm: not printed by the maker, for looks only
FRAME_T, BEND_R, CHIP_R, SKIN = 0.12, 0.35, 0.18, 0.03   # frame sheet, its outer bend, chip edges, termination over the ceramic
CAP_L, CHIP_GAP, FOOT_GAP, FRAME_LIP = 0.75, 0.06, 0.18, 0.05  # termination length, between chips, foot to chip, frame past the chips
ARC = 8                                                  # flat steps per quarter turn
METAL, TIN, CERAMIC = (0.70, 0.70, 0.72), (0.86, 0.86, 0.88), (0.45, 0.33, 0.22)


def _arc(cx, cy, r, start):
    """Points of a quarter turn, anticlockwise from `start` degrees."""
    return [(cx + r * math.cos(a), cy + r * math.sin(a)) for a in (math.radians(start + 90 * i / ARC) for i in range(ARC + 1))]


def rounded(u0, u1, v0, v1, r):
    """An anticlockwise rectangle with round corners."""
    return _arc(u1 - r, v1 - r, r, 0) + _arc(u0 + r, v1 - r, r, 90) + _arc(u0 + r, v0 + r, r, 180) + _arc(u1 - r, v0 + r, r, 270)


class Writer:
    """STEP entities; `prism` adds one solid: a profile in the two axes after `axis` (cyclic), drawn out along `axis`."""

    def __init__(self):
        self.e, self.solids, self.styled = [], [], []

    def add(self, text):
        self.e.append(text)
        return len(self.e)

    def xyz(self, kind, v):
        return self.add(f"{kind}('',({','.join(repr(round(float(c), 9) + 0.0) for c in v)}))")

    def prism(self, name, axis, profile, lo, hi, rgb):
        profile = [(round(u, 6), round(v, 6)) for u, v in profile]
        profile = [p for i, p in enumerate(profile) if p != profile[i - 1]]
        n = len(profile)
        if sum(profile[i - 1][0] * p[1] - p[0] * profile[i - 1][1] for i, p in enumerate(profile)) < 0:
            profile.reverse()

        def at(u, v, w):
            out = [0.0, 0.0, 0.0]
            out[axis], out[(axis + 1) % 3], out[(axis + 2) % 3] = w, u, v
            return out

        pos = [at(u, v, w) for w in (lo, hi) for u, v in profile]        # 0..n-1 at lo, n..2n-1 at hi
        point = [self.xyz("CARTESIAN_POINT", p) for p in pos]
        vertex = [self.add(f"VERTEX_POINT('',#{p})") for p in point]
        curve = {}

        def edge(a, b):
            """The oriented edge a to b; the two faces that share it use one EDGE_CURVE."""
            key = min(a, b), max(a, b)
            if key not in curve:
                d = [q - p for p, q in zip(pos[key[0]], pos[key[1]])]
                size = math.hypot(*d)
                vec = self.add(f"VECTOR('',#{self.xyz('DIRECTION', [c / size for c in d])},{round(size, 9)!r})")
                line = self.add(f"LINE('',#{point[key[0]]},#{vec})")
                curve[key] = self.add(f"EDGE_CURVE('',#{vertex[key[0]]},#{vertex[key[1]]},#{line},.T.)")
            return self.add(f"ORIENTED_EDGE('',*,*,#{curve[key]},.{'T' if a < b else 'F'}.)")

        def face(ring, normal, ref):
            loop = self.add("EDGE_LOOP('',(" + ",".join(f"#{edge(a, b)}" for a, b in zip(ring, ring[1:] + ring[:1])) + "))")
            place = self.add(f"AXIS2_PLACEMENT_3D('',#{point[ring[0]]},#{self.xyz('DIRECTION', normal)},#{self.xyz('DIRECTION', ref)})")
            bound, plane = self.add(f"FACE_OUTER_BOUND('',#{loop},.T.)"), self.add(f"PLANE('',#{place})")
            return self.add(f"ADVANCED_FACE('',(#{bound}),#{plane},.T.)")

        faces = [face(list(range(n))[::-1], at(0, 0, -1), at(1, 0, 0)), face(list(range(n, 2 * n)), at(0, 0, 1), at(1, 0, 0))]
        for i in range(n):
            j = (i + 1) % n
            du, dv = profile[j][0] - profile[i][0], profile[j][1] - profile[i][1]
            size = math.hypot(du, dv)
            faces.append(face([i, j, n + j, n + i], at(dv / size, -du / size, 0), at(0, 0, 1)))
        shell = self.add("CLOSED_SHELL('',(" + ",".join(f"#{f}" for f in faces) + "))")
        solid = self.add(f"MANIFOLD_SOLID_BREP('{name}',#{shell})")
        colour = self.add(f"COLOUR_RGB('',{','.join(repr(float(c)) for c in rgb)})")
        fill = self.add(f"FILL_AREA_STYLE('',(#{self.add(f"FILL_AREA_STYLE_COLOUR('',#{colour})")}))")
        side = self.add(f"SURFACE_SIDE_STYLE('',(#{self.add(f'SURFACE_STYLE_FILL_AREA(#{fill})')}))")
        style = self.add(f"PRESENTATION_STYLE_ASSIGNMENT((#{self.add(f'SURFACE_STYLE_USAGE(.BOTH.,#{side})')}))")
        self.solids.append(solid)
        self.styled.append(self.add(f"STYLED_ITEM('color',(#{style}),#{solid})"))

    def text(self, name):
        """The whole file, in millimetres."""
        add = self.add
        app = add("APPLICATION_CONTEXT('automotive design')")
        add(f"APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,#{app})")
        product = add(f"PRODUCT('{name}','{name}','',(#{add(f"PRODUCT_CONTEXT('',#{app},'mechanical')")}))")
        add(f"PRODUCT_RELATED_PRODUCT_CATEGORY('part','',(#{product}))")
        form, ctx = add(f"PRODUCT_DEFINITION_FORMATION('','',#{product})"), add(f"PRODUCT_DEFINITION_CONTEXT('part definition',#{app},'design')")
        shape = add(f"PRODUCT_DEFINITION_SHAPE('','',#{add(f"PRODUCT_DEFINITION('design','',#{form},#{ctx})")})")
        mm = add("(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))")
        rad, sr = add("(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))"), add("(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT())")
        unc = add(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-05),#{mm},'distance_accuracy_value','')")
        space = add(f"(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#{unc}))"
                    f"GLOBAL_UNIT_ASSIGNED_CONTEXT((#{mm},#{rad},#{sr}))REPRESENTATION_CONTEXT('',''))")
        o, z, x = self.xyz("CARTESIAN_POINT", (0, 0, 0)), self.xyz("DIRECTION", (0, 0, 1)), self.xyz("DIRECTION", (1, 0, 0))
        origin = add(f"AXIS2_PLACEMENT_3D('',#{o},#{z},#{x})")
        ids = lambda items: ",".join(f"#{i}" for i in items)
        rep = add(f"ADVANCED_BREP_SHAPE_REPRESENTATION('',({ids([origin, *self.solids])}),#{space})")
        add(f"SHAPE_DEFINITION_REPRESENTATION(#{shape},#{rep})")
        add(f"MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',({ids(self.styled)}),#{space})")
        return (f"ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('{DRAWN}'),'2;1');\nFILE_NAME('{name}.step','',(''),(''),'eda.step','eda.step','');\n"
                "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));\nENDSEC;\nDATA;\n"
                + "".join(f"#{i}={t};\n" for i, t in enumerate(self.e, 1)) + "ENDSEC;\nEND-ISO-10303-21;\n")


def stacked_frame(name, length, width, height, foot):
    """Two chip capacitors, one on the other, between two bent metal plates whose feet stand on z = 0."""
    w, x, y = Writer(), length / 2, width / 2
    inner = x - FRAME_T                                   # the chips reach the inside of the frame
    z0, top = FRAME_T + FOOT_GAP, height - FRAME_LIP
    each, half = (top - z0 - CHIP_GAP) / 2, y - FRAME_LIP
    if each < 4 * CHIP_R or 2 * CAP_L >= 2 * inner or foot >= x or foot <= BEND_R:
        raise ValueError("the datasheet sizes do not fit this shape")
    # the plate and its foot, as (x, z): up the outside, down the inside
    plate = [(x - foot, 0)] + _arc(x - BEND_R, BEND_R, BEND_R, 270) + [(x, height), (inner, height)] \
        + _arc(x - BEND_R, BEND_R, BEND_R - FRAME_T, 270)[::-1] + [(x - foot, FRAME_T)]
    for sign, tag in ((-1, "1"), (1, "2")):
        w.prism(f"frame {tag}", 1, [(z, sign * u) for u, z in plate], -y, y, METAL)
    for k, tag in ((0, "lower"), (1, "upper")):
        z = z0 + k * (each + CHIP_GAP)
        outer = rounded(-half, half, z, z + each, CHIP_R)
        body = rounded(-half + SKIN, half - SKIN, z + SKIN, z + each - SKIN, CHIP_R - SKIN)
        w.prism(f"{tag} chip", 0, body, -inner + CAP_L, inner - CAP_L, CERAMIC)
        w.prism(f"{tag} termination 1", 0, outer, -inner, -inner + CAP_L, TIN)
        w.prism(f"{tag} termination 2", 0, outer, inner - CAP_L, inner, TIN)
    return w.text(name)


SHAPES = {"stacked_frame": stacked_frame}
