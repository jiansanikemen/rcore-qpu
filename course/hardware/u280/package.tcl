# The work directory is disposable. The input RTL stays in the worktree.
set_param general.maxThreads 2
set source_dir [file normalize [file dirname [info script]]]
set rtl_dir [file normalize [file join $source_dir .. .. rtl]]
set ip_dir [file normalize ip]
create_project -force qpu_project ./qpu_project -part xcu280-fsvh2892-2L-e
add_files [list [file join $source_dir qpu_u280.sv] \
                [file join $rtl_dir qpu_regs.sv] \
                [file join $rtl_dir qpu_axi_lite.sv]]
set_property top qpu_u280 [current_fileset]
update_compile_order -fileset sources_1
ipx::package_project -root_dir $ip_dir -vendor ecnu.edu.cn -library course \
    -taxonomy /UserIP -import_files -set_current true
set core [ipx::current_core]
set_property sdx_kernel true $core
set_property sdx_kernel_type rtl $core
set_property vitis_drc {ctrl_protocol user_managed} $core
set_property supported_families {virtexuplusHBM Production} $core
ipx::associate_bus_interfaces -busif s_axi_qpu -clock ap_clk $core

set memory_map [ipx::get_memory_maps s_axi_qpu -of_objects $core]
set block [lindex [ipx::get_address_blocks -of_objects $memory_map] 0]
set_property range 4096 $block
set_property width 32 $block
foreach {name offset access} {
    VERSION     0x00 read-only
    STATUS      0x04 read-only
    CONTROL     0x08 write-only
    JOB_ID      0x0c read-write
    EXEC_TICKS  0x10 read-write
    SEED        0x14 read-write
    RESULT      0x18 read-only
    IRQ_STATUS  0x1c read-only
    ERROR_CODE  0x20 read-only
    IRQ_ENABLE  0x24 read-write
    BUSY_LO     0x28 read-only
    BUSY_HI     0x2c read-only
} {
    set reg [ipx::add_register $name $block]
    set_property address_offset $offset $reg
    set_property size 32 $reg
    set_property access $access $reg
}
ipx::update_checksums $core
ipx::save_core $core
ipx::check_integrity -kernel $core
package_xo -force -xo_path ./qpu_u280.xo -kernel_name qpu_u280 \
    -ip_directory $ip_dir -ctrl_protocol user_managed
