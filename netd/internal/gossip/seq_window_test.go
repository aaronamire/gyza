package gossip

import (
	"math/rand"
	"testing"
)

// The window must agree with the definition it replaces a high-water mark
// for: accept a seq iff it was never accepted before and is not more than
// seqWindowBits-1 below the highest accepted seq. A set is that definition
// with no cleverness, so it is the oracle.
func TestSeqWindowMatchesReferenceSet(t *testing.T) {
	rng := rand.New(rand.NewSource(1))
	for trial := 0; trial < 200; trial++ {
		var e seqEntry
		seen := map[int64]bool{}
		var high int64
		base := int64(1_000_000) + rng.Int63n(1_000_000)
		for step := 0; step < 3000; step++ {
			var seq int64
			switch rng.Intn(4) {
			case 0: // a far jump (a restart, or a long-idle sender)
				seq = high + 1 + rng.Int63n(5000)
			case 1: // a duplicate of something already accepted, if any
				seq = high - rng.Int63n(1500)
			default: // near the top, reordered either side
				seq = high + rng.Int63n(40) - 20
			}
			if high == 0 {
				seq = base
			}
			want := seq > 0 && !seen[seq] && (high == 0 || seq > high-seqWindowBits)
			got := e.accept(seq)
			if got != want {
				t.Fatalf("trial %d step %d: accept(%d) with high=%d = %v, want %v",
					trial, step, seq, high, got, want)
			}
			if got {
				seen[seq] = true
				if seq > high {
					high = seq
				}
			}
		}
	}
}

// The case that was losing data: two deltas validated concurrently and
// delivered swapped. Both must be accepted, and each exactly once.
func TestSeqWindowAcceptsAReorderedPairExactlyOnce(t *testing.T) {
	var e seqEntry
	if !e.accept(1001) || !e.accept(1000) {
		t.Fatal("reordered pair 1001, 1000: both are new and both must be accepted")
	}
	if e.accept(1000) || e.accept(1001) {
		t.Fatal("redelivery of either member of the pair must be rejected")
	}
}

func TestSeqWindowRejectsBelowTheWindowAndNonPositive(t *testing.T) {
	var e seqEntry
	e.accept(10_000)
	if e.accept(10_000 - seqWindowBits) {
		t.Fatal("a seq a full window below the high-water mark must be rejected")
	}
	if !e.accept(10_000 - seqWindowBits + 1) {
		t.Fatal("the oldest seq still inside the window is new and must be accepted")
	}
	var z seqEntry
	if z.accept(0) || z.accept(-5) {
		t.Fatal("seq <= 0 is never issued and must be rejected")
	}
}

// Shifting across word boundaries is where a bitmap goes wrong.
func TestSeqWindowShiftAcrossWordBoundaries(t *testing.T) {
	for _, n := range []uint64{1, 63, 64, 65, 127, 128, 129, 1000, 1023} {
		var w seqWindow
		w.set(1)
		w.shift(n)
		for off := uint64(0); off < seqWindowBits; off++ {
			want := off == 1+n
			if w.get(off) != want {
				t.Fatalf("shift %d: bit %d = %v, want %v", n, off, w.get(off), want)
			}
		}
	}
}
