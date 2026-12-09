"""Credit Risk Lifecycle Lab: assume an existing credit model, evaluate, explain, monitor and govern it.

Ownership stays in each repository (see docs/labs/credit_risk/ARCHITECTURE.md): RiskCredit owns the
public PD model, Credit Score owns serving and its registry semantics, IFRS17_Risk owns the ECL engine.
This package only adapts, evaluates and orchestrates them offline, plus a synthetic lab family.
"""
