c!include "bbb.h"
c!include "../com/com.h"
c!include "../mppl.h"
c!include "../sptodp.h"

c-----------------------------------------------------------------------
c     Exchange pairs of the pandf tree (YOLO T481 C2; design:
c     interface-layer.md § 3.3 and § 4.8): one routine per pair, writing
c     both sides. Empty until step C4 moves the first pairs here
c     (xp_ioniz_h, xp_recomb_h, xp_imp_chain, xp_h2_dissoc).
c-----------------------------------------------------------------------
