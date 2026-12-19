# Related work

*CC BY 4.0. Checked 18 December 2026.*

Arborama combines existing methods; this page credits them and the nearest work we know of. It makes no claim
to be the first of anything.

## Methods used

- **Space colonisation.** Runions, A., Lane, B. and Prusinkiewicz, P. (2007). Modeling trees with a space
  colonization algorithm. Eurographics Workshop on Natural Phenomena. doi:10.2312/NPH/NPH07/063-070.
- **Pipe model.** Shinozaki, K. et al. (1964). A quantitative analysis of plant form: the pipe model theory.
  I. Basic analyses. Japanese Journal of Ecology 14(3): 97-105. doi:10.18960/seitai.14.3_97.
- **Tree tops from a canopy height model.** Popescu, S. C. and Wynne, R. H. (2004). Seeing the trees in the forest.
  Photogrammetric Engineering and Remote Sensing 70(5): 589-604. doi:10.14358/PERS.70.5.589.
- **Stem diameter from height and crown diameter.** Jucker, T. et al. (2017). Allometric equations for integrating
  remote sensing imagery into forest monitoring programmes. Global Change Biology 23: 177-190. doi:10.1111/gcb.13388
  (CC BY 4.0). Arborama uses the paper's global equation (Eqn 6) and its region-by-group fits (Table S4).
- **Crown base defaults.** McPherson, E. G., van Doorn, N. S. and Peper, P. J. (2016). Urban tree database. USDA Forest
  Service Research Data Archive, RDS-2016-0005. doi:10.2737/RDS-2016-0005. USDA Forest Service data; the Forest
  Service asks users to cite it. Arborama uses median live crown ratios computed from its raw data, and the
  `usda_utd_urban` stem-diameter preset fits the Jucker et al. model form to the same open data.
- **Scan skeletons** (the scan path, not used in the airborne-only demo). Xu, H., Gossett, N. and Chen, B. (2007).
  Knowledge and heuristic-based modeling of laser-scanned trees. ACM Transactions on Graphics 26(4).
  doi:10.1145/1289603.1289610.
- **Recording evidence.** The London Charter for the computer-based visualisation of cultural heritage (2009,
  https://londoncharter.org/) separates evidence from hypothesis; the Extended Matrix records the source behind each
  reconstructed element (Demetrescu, E. (2018). Virtual reconstruction as a scientific tool: the Extended Matrix and
  source-based modelling approach. Communications in Computer and Information Science 817.
  doi:10.1007/978-3-319-76992-9_7). Arborama's measured / estimated / guessed labels follow that idea for trees.
- **Allometry bias correction.** Baskerville, G. L. (1972). Use of logarithmic regression in the estimation of plant
  biomass. Canadian Journal of Forest Research 2(1): 49-53. doi:10.1139/x72-009.
- **Sun position.** NOAA solar calculator (https://gml.noaa.gov/grad/solcalc/), after Meeus, J. (1998). Astronomical
  Algorithms, 2nd edition. Willmann-Bell. ISBN 0-943396-61-1.
- **Clear sky, in the Blender add-on.** Relative air mass: Kasten, F. and Young, A. T. (1989). Revised optical air
  mass tables and approximation formula. Applied Optics 28(22): 4735-4738. doi:10.1364/AO.28.004735. Direct beam:
  Meinel, A. B. and Meinel, M. P. (1976). Applied Solar Energy. Addison-Wesley, with the altitude term of Laue, E. G.
  (1970). The measurement of solar spectral irradiance at different terrestrial elevations. Solar Energy 13(1):
  43-57. doi:10.1016/0038-092X(70)90006-X. Diffuse: Liu, B. Y. H. and Jordan, R. C. (1960). The interrelationship
  and characteristic distribution of direct, diffuse and total solar radiation. Solar Energy 4(3): 1-19.
  doi:10.1016/0038-092X(60)90062-1. Rayleigh optical depth: Bodhaine, B. A. et al. (1999). On Rayleigh optical
  depth calculations. Journal of Atmospheric and Oceanic Technology 16(11): 1854-1861.
  doi:10.1175/1520-0426(1999)016<1854:ORODC>2.0.CO;2.

## Nearest work on trees

- Hu, S., Li, Z., Zhang, Z., He, D. and Wimmer, M. (2017). Efficient tree modeling from airborne LiDAR point clouds.
  Computers and Graphics. doi:10.1016/j.cag.2017.04.004. Segments airborne trees and grows branches in them.
- Lee, J. J., Li, B., Beery, S., Huang, J., Fei, S., Yeh, R. A. and Beneš, B. (2024). Tree-D Fusion: simulation-ready
  tree dataset from single images with diffusion priors. ECCV 2024. arXiv:2407.10330. Grows a model for each real
  street tree inside an envelope predicted from one photo.
- Xu, D., Yang, X., Wang, C., Xi, X. and Fan, G. (2024). Three-dimensional reconstruction of forest scenes with
  tree-shrub-grass structure using airborne LiDAR point cloud. Forests 15(9): 1627. doi:10.3390/f15091627. Trunk
  cylinders and alpha-shape crowns from airborne LiDAR.
- Münzinger et al. (2022), Urban Forestry and Urban Greening, doi:10.1016/j.ufug.2022.127637. City-wide crowns from
  airborne LiDAR as CityGML.
- Gobeawan, L. et al. (2018). Modeling trees for Virtual Singapore: from data acquisition to CityGML models. ISPRS
  Archives XLII-4/W10: 55-62. A framework for a whole city's trees from airborne and mobile LiDAR; the city-scale
  output was simple shape models, with per-tree fitting planned.
- Gobeawan, L., Liu, X., Lim, C. W., Raghavan, V., Chattoraj, J., Schindler, J. and Yang, F. (2024).
  TreeSpecies-PC2DT: automated tree species modeling from point clouds to digital twins. GRAPP 2024: 81-91.
  doi:10.5220/0012389700003660. Grows each tree inside a growth space from its own mobile or terrestrial scan, held to
  its measured trunk height, girth and lean, and records how each parameter was obtained. Earlier steps: Gobeawan et
  al. (2019), LNCS CGI 2019: 304-315, doi:10.1007/978-3-030-22514-8_25; Gobeawan et al. (2021), Transactions on
  Computational Science XXXVIII: 17-35, doi:10.1007/978-3-662-63170-6_2.
- Xu, H., He, B., Zhang, C., Lin, H., Pan, T., Kuai, X. and Guo, R. (2026). FitTree: robust 3D tree mesh reconstruction
  from point clouds. International Journal of Digital Earth 19(1): 2633848. doi:10.1080/17538947.2026.2633848.
  Uses a single tree's own scanned crown points as space-colonisation attractors inside an alpha-shape envelope.
- Wang, W. et al. (2023). Branching the limits: robust 3D tree reconstruction from incomplete laser point clouds.
  International Journal of Applied Earth Observation and Geoinformation 125: 103557. doi:10.1016/j.jag.2023.103557.
  Alpha shapes with an L-system crown.
- Tools used with LiDAR and Blender: [BlenderGIS](https://github.com/domlysz/BlenderGIS),
  [Blosm](https://github.com/vvoovv/blosm); scan reconstruction: TreeQSM (Raumonen et al. 2013, Remote Sensing 5(2):
  491-520, doi:10.3390/rs5020491), AdTree (Du et al. 2019, Remote Sensing 11(18): 2074, doi:10.3390/rs11182074),
  [3D Forest](https://github.com/VUKOZ-OEL/3d-forest), [Smart-Tree](https://github.com/uc-vision/smart-tree).
