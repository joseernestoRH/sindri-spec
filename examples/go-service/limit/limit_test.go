package limit

import (
	"errors"
	"math"
	"sync"
	"testing"
)

func newDaily(t *testing.T, max int64) *Daily {
	t.Helper()
	d, err := NewDaily(max)
	if err != nil {
		t.Fatal(err)
	}
	return d
}

func TestReserve(t *testing.T) {
	tests := []struct {
		name    string
		amounts []int64
		want    error
	}{
		{"exactly the limit", []int64{600, 400}, nil},
		{"over the limit", []int64{600, 401}, ErrExceeded},
		{"zero", []int64{0}, ErrInvalidAmount},
		{"negative", []int64{-1}, ErrInvalidAmount},
		{"does not overflow", []int64{1, math.MaxInt64}, ErrExceeded},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			d := newDaily(t, 1000)
			var err error
			for _, amount := range tt.amounts {
				err = d.Reserve("a", amount)
			}
			if !errors.Is(err, tt.want) {
				t.Fatalf("got %v, want %v", err, tt.want)
			}
		})
	}
}

func TestRejectedAmountIsNotCounted(t *testing.T) {
	d := newDaily(t, 1000)
	if err := d.Reserve("a", 1001); !errors.Is(err, ErrExceeded) {
		t.Fatal(err)
	}
	if err := d.Reserve("a", 1000); err != nil {
		t.Fatal(err)
	}
}

func TestConcurrentReservesNeverExceedTheLimit(t *testing.T) {
	d := newDaily(t, 50)
	var wg sync.WaitGroup
	for i := 0; i < 200; i++ {
		wg.Add(1)
		go func() { defer wg.Done(); _ = d.Reserve("a", 1) }()
	}
	wg.Wait()
	if d.used["a"] != 50 {
		t.Fatalf("used %d, want 50", d.used["a"])
	}
}

func TestNewDailyRejectsInvalidLimit(t *testing.T) {
	if _, err := NewDaily(0); err == nil {
		t.Fatal("expected an error")
	}
}
