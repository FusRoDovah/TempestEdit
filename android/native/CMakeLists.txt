# The parts of Pillow and pillow-heif that are written in C, for Android. Their own setup.py cannot
# build for another system. Called by build.sh, which has built the libraries before.
cmake_minimum_required(VERSION 3.22)
project(tempestedit_native C CXX)

set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
file(READ "${PILLOW}/setup.py" setup)

# The lists of files are taken from Pillow's own setup.py, so that a new version needs no change here.
function(files_of name folder result)
  string(REGEX MATCH "\n${name} = \\(([^)]*)\\)" found "${setup}")
  string(REGEX MATCHALL "\"[A-Za-z0-9_]+\"" names "${CMAKE_MATCH_1}")
  set(files)
  foreach(entry ${names})
    string(REPLACE "\"" "" entry "${entry}")
    list(APPEND files "${PILLOW}/${folder}/${entry}.c")
  endforeach()
  set(${result} ${files} PARENT_SCOPE)
endfunction()

function(extension name)
  cmake_parse_arguments(PART "" "" "SOURCES;LIBS" ${ARGN})
  add_library(${name} MODULE ${PART_SOURCES})
  set_target_properties(${name} PROPERTIES PREFIX "" SUFFIX ".so")
  target_include_directories(${name} PRIVATE ${PYTHON_INCLUDE} ${PREFIX}/include ${PREFIX}/include/freetype2
    ${PILLOW}/src ${PILLOW}/src/libImaging ${PILLOW}/src/thirdparty)
  target_link_libraries(${name} PRIVATE ${PART_LIBS} ${PYTHON_LIBRARY} m)
endfunction()

set(P ${PREFIX}/lib)
files_of(_IMAGING src IMAGING)
files_of(_LIB_IMAGING src/libImaging LIB_IMAGING)
extension(_imaging SOURCES ${PILLOW}/src/_imaging.c ${IMAGING} ${LIB_IMAGING} ${PILLOW}/src/libImaging/Mode.c
  LIBS ${P}/libtiff.a ${P}/libjpeg.a z)
target_compile_definitions(_imaging PRIVATE HAVE_LIBJPEG HAVE_LIBZ HAVE_LIBTIFF PILLOW_VERSION="${PILLOW_VERSION}")
extension(_imagingft SOURCES ${PILLOW}/src/_imagingft.c ${PILLOW}/src/libImaging/Mode.c LIBS ${P}/libfreetype.a z)
extension(_imagingcms SOURCES ${PILLOW}/src/_imagingcms.c ${PILLOW}/src/libImaging/Mode.c LIBS ${P}/liblcms2.a)
extension(_webp SOURCES ${PILLOW}/src/_webp.c ${PILLOW}/src/libImaging/Mode.c LIBS ${P}/libwebpmux.a ${P}/libwebpdemux.a ${P}/libwebp.a ${P}/libsharpyuv.a)
extension(_avif SOURCES ${PILLOW}/src/_avif.c ${PILLOW}/src/libImaging/Mode.c LIBS ${P}/libavif.a ${P}/libaom.a)
extension(_imagingmath SOURCES ${PILLOW}/src/_imagingmath.c ${PILLOW}/src/libImaging/Mode.c)
extension(_imagingmorph SOURCES ${PILLOW}/src/_imagingmorph.c ${PILLOW}/src/libImaging/Mode.c)
extension(_pillow_heif SOURCES ${HEIF}/pillow_heif/_pillow_heif.c LIBS ${P}/libheif.a ${P}/libde265.a z)
set_target_properties(_pillow_heif PROPERTIES LINKER_LANGUAGE CXX)
