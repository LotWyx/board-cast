// Тестовая прошивка для Cyclone III FPGA Starter Board (EP3C25F324C6).
// Обычно по светодиодам бежит огонёк; пока нажата KEY0 — все четыре мигают вместе.
// Выводы — из Cyclone III FPGA Starter Board Reference Manual (табл. 2–10, 2–11).
module blink (
    input  wire       clk_50,  // генератор 50 МГц, PIN_B9
    input  wire [3:0] key_n,   // KEY0..KEY3: 1 — отпущена, 0 — нажата
    output wire [3:0] led_n    // LED0..LED3: 0 — горит
);
    reg [25:0] cnt = 26'd0;
    always @(posedge clk_50)
        cnt <= cnt + 1'b1;

    // шаг огонька — 2^23 тактов (~0,17 с); мигание — ~3 раза в секунду
    wire [3:0] running = 4'b0001 << cnt[24:23];
    wire [3:0] all     = {4{cnt[23]}};
    wire [3:0] led     = key_n[0] ? running : all;

    assign led_n = ~led;
endmodule
