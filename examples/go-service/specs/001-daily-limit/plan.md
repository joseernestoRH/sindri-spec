# Implementation Plan: daily limit

**Feature**: 001-daily-limit | **Date**: 2026-12-21 | **Spec**: [spec.md](spec.md)

## Summary

A `limit` package with a tracker in memory, protected by a mutex.

## Design

| File | Action | Purpose | Requirements |
|---|---|---|---|
| limit/limit.go | create | Tracker and errors | FR-001, FR-002, FR-003, NFR-001 |
| limit/limit_test.go | create | Rules, limits and concurrency | all |

## Decisions

| Decision | Reason | Alternatives rejected |
|---|---|---|
| Amounts in `int64` cents | Exact arithmetic | `float64`: rounding errors |
| Compare with `max - used` | It cannot overflow | `used + amount > max`: overflows |
| One mutex | Simple and enough for this load | One lock per account: complexity without need |

## Test Strategy

Table-driven tests for the rules, and one concurrent test for NFR-001.

## Risks and Rollback

The totals are lost on restart. This is accepted in the scope.
