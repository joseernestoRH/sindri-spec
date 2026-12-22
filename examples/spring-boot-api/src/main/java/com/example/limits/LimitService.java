package com.example.limits;

import org.springframework.stereotype.Service;

@Service
public class LimitService {

    static final long DAILY_LIMIT_CENTS = 100_000;

    public boolean allows(long amountCents) {
        return amountCents > 0 && amountCents <= DAILY_LIMIT_CENTS;
    }
}
