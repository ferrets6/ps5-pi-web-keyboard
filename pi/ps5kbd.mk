# make -C btstack/port/libusb -f "$PWD/ps5kbd.mk" ps5kbd   (dalla cartella del progetto)
HERE := $(dir $(abspath $(lastword $(MAKEFILE_LIST))))
include Makefile
VPATH += $(HERE)
ps5kbd: ${CORE_OBJ} ${COMMON_OBJ} ${CLASSIC_OBJ} ${SDP_CLIENT} btstack_ring_buffer.o hid_device.o btstack_hid_parser.o ps5kbd.o
	${CC} $^ ${CFLAGS} ${LDFLAGS} -o $@
