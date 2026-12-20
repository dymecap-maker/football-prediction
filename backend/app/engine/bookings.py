"""Bookings model: Negative Binomial counts with multiplicative team / opponent / referee factors.

DEFINITIONS (documented per spec):
  bookings        = yellow cards + red cards shown to the team (provider counts; a second-yellow dismissal is
                    supplied by football-data/API-Football as 1 yellow + 1 red, so it counts as 2 bookings).
  booking_points  = 10 * yellow + 25 * red  (reporting only; NOT used for probabilities). Because providers do not
                    always flag second-yellow dismissals, points can overstate by 10 for those cases.
Probabilities reported: P(>=1), P(=2), P(=3), P(>=4) of `bookings`.

mean = league_mean(home/away) * team_factor * opponent_factor * referee_factor
each factor = shrunk ratio  (sum + k * league_rate * n_prior) / ... (Gamma-Poisson shrinkage, prior strength k matches)
Overdispersion alpha: Var = mu + alpha * mu^2, estimated by method of moments from league team-match counts.
"""
import numpy as np

DEFAULT_ALPHA = 0.12


def estimate_alpha(counts_and_means):
    """counts_and_means: list of (count, fitted_mean). Method-of-moments alpha, floored at 0."""
    if len(counts_and_means) < 100:
        return DEFAULT_ALPHA, False
    y = np.array([c for c, _ in counts_and_means], float)
    mu = np.array([m for _, m in counts_and_means], float)
    alpha = float(np.sum(((y - mu) ** 2 - mu)) / np.sum(mu ** 2))
    return float(np.clip(alpha, 0.0, 1.0)), True


def shrunk_factor(total, n, league_rate, k=8.0):
    """Gamma-Poisson posterior mean of team rate divided by league rate."""
    if league_rate <= 0:
        return 1.0
    return float(((total + k * league_rate) / (n + k)) / league_rate)


def expected_bookings(league_mean, team_f, opp_f, ref_f, w_ref=1.0):
    return float(league_mean * team_f * opp_f * (ref_f ** w_ref))


def sample_bookings(rng, mu, alpha, n):
    mu = np.broadcast_to(np.asarray(mu, float), (n,))
    if alpha < 1e-6:
        return rng.poisson(mu)
    r = 1.0 / alpha
    p = r / (r + mu)
    return rng.negative_binomial(r, p)
