package com.example.limits;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class LimitController {

    private final LimitService service;

    public LimitController(LimitService service) {
        this.service = service;
    }

    @GetMapping("/limits/check")
    public LimitResponse check(@RequestParam long amountCents) {
        return new LimitResponse(service.allows(amountCents));
    }

    public record LimitResponse(boolean allowed) {
    }
}
