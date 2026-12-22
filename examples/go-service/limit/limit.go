// Package limit controls how much an account can transfer per day.
package limit

import (
	"errors"
	"fmt"
	"sync"
)

// ErrInvalidAmount is returned when the amount is zero or negative.
var ErrInvalidAmount = errors.New("the amount must be greater than zero")

// ErrExceeded is returned when a transfer would go over the daily limit.
var ErrExceeded = errors.New("the daily limit was exceeded")

// Daily tracks the transferred total of each account for one day, in cents.
type Daily struct {
	mu   sync.Mutex
	max  int64
	used map[string]int64
}

// NewDaily creates a tracker that allows up to max cents per account.
func NewDaily(max int64) (*Daily, error) {
	if max <= 0 {
		return nil, fmt.Errorf("limit %d: %w", max, ErrInvalidAmount)
	}
	return &Daily{max: max, used: make(map[string]int64)}, nil
}

// Reserve adds amount to the account total, or changes nothing if it is not allowed.
func (d *Daily) Reserve(account string, amount int64) error {
	if amount <= 0 {
		return ErrInvalidAmount
	}
	d.mu.Lock()
	defer d.mu.Unlock()
	if amount > d.max-d.used[account] {
		return ErrExceeded
	}
	d.used[account] += amount
	return nil
}
