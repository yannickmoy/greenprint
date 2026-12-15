namespace Mini

/-- The square of a natural number. -/
def sq (n : ℕ) : ℕ := n * n

theorem sq_nonneg (n : ℕ) : 0 ≤ sq n := Nat.zero_le _

structure Level where
  o : ℕ

def Level.Gm (L : Level) : ℕ := L.o

end Mini
