package com.example.limits;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

class LimitControllerTest {

    private final MockMvc mvc =
            MockMvcBuilders.standaloneSetup(new LimitController(new LimitService())).build();

    @ParameterizedTest
    @CsvSource({"1,true", "100000,true", "100001,false", "0,false", "-1,false"})
    void checksTheLimit(long amount, boolean allowed) throws Exception {
        mvc.perform(get("/limits/check").param("amountCents", String.valueOf(amount)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.allowed").value(allowed));
    }

    @Test
    void rejectsTextAsAmount() throws Exception {
        mvc.perform(get("/limits/check").param("amountCents", "abc"))
                .andExpect(status().isBadRequest());
    }
}
