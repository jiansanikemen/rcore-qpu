set_param general.maxThreads 2
set project [file normalize [lindex $argv 0]]
set dest [pwd]
open_project -read_only $project
puts "PROJECT_BOARD_PART [get_property BOARD_PART [current_project]]"
puts "PROJECT_PART [get_property PART [current_project]]"
foreach board [get_board_parts -quiet xilinx.com:au280:part0:1.3] {
    report_property $board
}
open_run impl_1
puts "POWER_REVIEW_DESIGN [current_design]"
report_operating_conditions -file [file join $dest operating-conditions.rpt]
set ips [get_cells -hierarchical -filter {NAME == level0_i/ulp/qpu_u280_1}]
if {[llength $ips] != 1} { error "Routed QPU CU was not found" }
set pins [get_pins -of_objects $ips -filter {REF_PIN_NAME == ap_rst_n || REF_PIN_NAME == ap_clk}]
puts "POWER_REVIEW_QPU_PINS $pins"
puts "POWER_REVIEW_RAILS [get_power_rails -quiet]"
foreach rail [get_power_rails -regexp -nocase {.*vccint.*}] {
    report_property $rail
}
report_power -hier all -hierarchical_depth 5 -advisory -file [file join $dest routed-power-advisory.rpt]
report_switching_activity -file [file join $dest qpu-pins-activity.rpt] $pins
