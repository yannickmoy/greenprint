import Mini.Basic

open Mini

theorem two_sq : Mini.sq 2 = 4 := by
  rfl

theorem both : 0 ≤ sq 2 ∧ 0 ≤ sq 3 :=
  ⟨sq_nonneg 2, _root_.Mini.sq_nonneg 3⟩

theorem first_part : 0 ≤ sq 2 := both.1

theorem level_bound (L : Mini.Level) : L.Gm ≤ L.o := le_refl _

theorem unfinished : sq 3 = 9 := by
  sorry
